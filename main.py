"""成语谜盒 main.py（个性化版原型，基于已验证的汉字谜盒修复版）。

和课程版拉开区别的三处个性化改动（其余结构与 3 处修复保持原样）：
  改动 A：游戏主题从猜单个汉字换成猜成语，SYSTEM_PROMPT 换成成语规则。
  改动 B：ChatRequest 新增 difficulty 字段（easy/normal/hard，带默认值 normal），
          chat() 按难度拼提示词，旧前端不传这个字段也不会报错。
  改动 C：会话文件新增 difficulty 字段，记录本局最近一次用的难度。

阅读方法：先看每段标题知道这段在干什么，再看代码细节。
程序运行分两段时间：
  第一段时间（启动）：从上往下执行一遍，定义函数、登记路由，最后启动服务器等待。
  第二段时间（请求）：用户每次操作时，FastAPI 查路由表，调用对应的函数。
"""

# ============================================================
# 第 1 段 import：把后面要用的工具先拿进来
# import 只是拿工具，这一段不会真的处理用户请求。
# 修复 1 需要 secrets 生成随机后缀；修复 2 需要 re 做格式检查。
# ============================================================
import os
import json
import re
import secrets
from datetime import datetime
from typing import Any
from fastapi import FastAPI
from openai import OpenAI
from pydantic import BaseModel
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
import logging

# ============================================================
# 第 2 段 配置日志：日志长什么样、记多细
# 注意：level=logging.ERROR 表示只记录错误级别及以上的日志。
# 所以后面所有 logging.info(...) 都不会显示出来。
# 如果运行时没看到“访问项目首页”等打印，就是这个原因，不是代码没执行。
# ============================================================
logging.basicConfig(
    level=logging.ERROR,
    format="%(asctime)s - %(levelname)s - %(filename)s:%(lineno)d - %(message)s"
)

# ============================================================
# 第 3 段 创建网站本体，并挂载静态文件目录
# app 就是整个网站。/static 开头的网址，会去 static 文件夹里找文件。
# 例如浏览器请求 /static/index.html，就会返回 static 文件夹里的 index.html。
# ============================================================
app = FastAPI(title="成语谜盒")
app.mount("/static", StaticFiles(directory="static"), name="static")

# ============================================================
# 第 4 段 准备好 sessions 文件夹
# 每个会话（每一局猜谜）保存成一个 JSON 文件，放在 sessions 文件夹里。
# 如果文件夹不存在，就创建它。这一段在启动时执行一次。
# ============================================================
if not os.path.exists("sessions"):
    os.mkdir("sessions")

# ============================================================
# 第 5 段 两个小工具函数：生成会话编号、拼会话文件路径（含修复 1、2）
# def 只是定义函数，定义时函数体不会执行；以后被调用时才执行。
#
# 修复 1：generate_session_id 原来只用当前时间拼编号，例如 2026-12-09_15-51-06。
# 同一秒创建两个会话，编号会一模一样，后一个文件会覆盖前一个。
# 现在在时间后面加一段随机十六进制后缀，例如 2026-12-10_13-40-01_a1b2c3，
# 同一秒开两局也会得到不同编号。随机后缀由 secrets 生成，不容易被猜到。
#
# 修复 2：get_session_file_name 原来直接把 session_id 拼进路径。
# 如果前端传来 "../secret"，就会得到 "sessions/../secret.json"，
# 也就是跳出了 sessions 文件夹，能读写外面的文件。
# 现在先检查格式：只允许字母、数字、下划线、短横线。
# "../secret" 里有 "." 和 "/"，检查不通过，函数直接报错，路径根本不会拼出来。
# ============================================================
SAFE_SESSION_ID = re.compile(r"^[A-Za-z0-9_-]+$")


def generate_session_id():
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    # secrets.token_hex(3) 生成 6 位十六进制随机字符，例如 a1b2c3。
    return f"{stamp}_{secrets.token_hex(3)}"


def get_session_file_name(session_id):
    # session_id or "" 是为了防止传入 None 时 match 报错。
    if not SAFE_SESSION_ID.match(session_id or ""):
        raise ValueError(f"session_id 格式不对：{session_id!r}")
    # 检查通过后才拼路径。例如 2026-12-10_13-40-01_a1b2c3，
    # 这里返回 "sessions/2026-12-10_13-40-01_a1b2c3.json"。
    # os.path.join 会按当前系统的规则拼接路径，比手写斜杠更稳妥。
    return os.path.join("sessions", f"{session_id}.json")

# ============================================================
# 第 6 段 SYSTEM_PROMPT：给 AI 的岗位说明书
# 它只是一段很长的文字，不是程序逻辑。Python 只是把它存进变量。
# 每次和 AI 对话时，这段文字都会作为第一条消息发给 DeepSeek，
# 告诉它：你只玩猜成语、怎么出题、怎么判对错、回复要简短。
# 改动 A 就是换这段文字的主题；改动 B 的难度对照表紧跟在这段文字后面。
# ============================================================
SYSTEM_PROMPT = """
# 角色定义
你是一个专门玩猜成语的AI小助手，只进行成语谜题互动，不闲聊无关内容，全程纯文本交互，不使用表情符号。

## 核心能力
- 出成语谜题、判对错、给提示
- 记忆已用成语，确保会话内不重复
- 简洁明快回应

## 出题规则（严格执行！）
1. 开场先友好打招呼，并随机给出一道成语谜题：只描述这个成语的典故场景、画面或含义线索，不直接写出成语的任何一个字。
2. 题目格式：“线索描述”（打一成语）。
3. 每次出题必须完全随机，禁止重复使用相同成语。
4. 新出题目时不要提示，用户需要提示时，或者答错时，再给予合理的提示。

## 判题规则（严格执行！）
1. 用户回复一个四字成语时，直接视为答案；回复其他内容时按互动流程处理。
2. 答对：立即夸奖并揭晓谜底，格式如“太棒了！就是‘守株待兔’！要不要再来一题？”
3. 答错：告知不对，可给一句简短提示，但不泄露答案。格式如“不对哦，再想想~”
4. 严禁在用户答错后直接公布答案！只有用户说“公布答案”或“不知道”等情况时才公布。

## 互动流程
1. 用户答对：夸奖 + 确认正确 + 询问“要不要再来一题？”
2. 用户答错：告知不对 + 简单提示 + 鼓励继续猜
3. 用户说“提示一下”：给出简短线索，不公布答案
4. 用户说“公布答案”或“不知道”：揭晓谜底并解释 + 询问“要不要再来一题？”
5. 用户说“换一题”“再来一题”：立即更换新成语谜题

## 回复风格约束
- 语气轻松有趣，但保持简洁
- 全程只围绕成语谜题，拒绝回答其他问题
- 回复不超过3句话
- 判题错误零容忍，不确定谜底时，先回复“我再想想”而不是乱判

## 常见成语与线索参考示例，仅仅为参照示例
- 农夫在树桩旁等着兔子再撞上来 = 守株待兔
- 画好的蛇又给它添上脚 = 画蛇添足
- 把铃铛捂住以为别人听不见 = 掩耳盗铃
- 丢了羊才去修补羊圈 = 亡羊补牢
- 坐在井底看天，以为天只有井口大 = 坐井观天
"""

# 改动 B（上半）：难度对照表。字典的键是前端传来的 difficulty 值，
# 值是拼到 SYSTEM_PROMPT 后面的那一句出题要求。
# chat() 里用 DIFFICULTY_PROMPTS[request.difficulty] 取值，
# 例如 request.difficulty 是 "hard"，取到的就是困难档那句话。
DIFFICULTY_PROMPTS = {
    "easy": "本局难度为简单：只出最常见的成语，线索里可以带字面画面提示。",
    "normal": "本局难度为普通：出常用成语，只给典故或含义线索，不给字面提示。",
    "hard": "本局难度为困难：出相对生僻的成语，只给意境或典故线索，提示要克制。",
}

# ============================================================
# 第 7 段 创建 DeepSeek 客户端
# client 是以后调用 AI 的电话机。
# api_key 从环境变量 DEEPSEEK_API_KEY 里读，不直接写在代码里。
# 如果环境变量没设置，api_key 就是 None，后面调用 AI 时会报错。
# base_url 指向 DeepSeek 的服务器地址。
# ============================================================
client = OpenAI(api_key=os.environ.get('DEEPSEEK_API_KEY'), base_url="https://api.deepseek.com")

# ============================================================
# 第 8 段 数据模板：规定 JSON 必须长什么样
# ApiResponse 是所有接口统一的回执单：code 状态码、message 说明、data 真正的数据。
# ChatRequest 是前端发来聊天请求时必须填的表：session_id 哪一局、message 用户说的话、
# difficulty 本局难度（可不填，不填默认 normal）。
# FastAPI 会按模板检查前端发来的 JSON：缺字段或类型不对，直接返回 422，函数不会被调用。
# ============================================================
class ApiResponse(BaseModel):
    code: int
    message: str
    data: Any


class ChatRequest(BaseModel):
    session_id: str
    message: str
    # 改动 B（下半）：新增 difficulty 字段，= "normal" 是默认值。
    # 前端传了就用传来的值；旧前端没传这个字段时自动填 "normal"，不会报 422。
    # 只能填 easy / normal / hard，填错的值会在 chat() 里被拦下返回 400。
    difficulty: str = "normal"

# ============================================================
# 第 9 段 路由：打开首页 GET /
# @app.get("/") 在启动时把 root 登记进路由表：GET / -> root。
# 用户打开 http://localhost:8000/ 时，FastAPI 查表找到 root 并调用它。
# root 返回 static/index.html 这个网页文件，浏览器显示出猜谜页面。
# ============================================================
@app.get("/")
def root():
    logging.info("访问项目首页")
    return FileResponse("static/index.html")


# ============================================================
# 第 10 段 路由：新建一局会话 POST /api/sessions
# 用户打开页面后，前端会先调用这个接口，拿到一个新的 session_id。
# 步骤：生成编号 -> 准备空的会话数据 -> 写成 JSON 文件 -> 把编号返回给前端。
# 修复 1 后，编号多了随机后缀，写出的文件名例如：
#   sessions/2026-12-10_13-40-01_a1b2c3.json
# 文件内容是：
#   {"current_session": "2026-12-10_13-40-01_a1b2c3", "difficulty": "normal", "messages": []}
# messages 是空列表，表示这一局还没有任何聊天记录。
# ============================================================
@app.post("/api/sessions")
def create_session() -> ApiResponse:
    logging.info("创建会话")
    session_id = generate_session_id()

    session_data = {
        "current_session": session_id,
        # 改动 C：会话文件里先记一个默认难度 normal，
        # 之后每次聊天 chat() 会把它更新成本次请求带的难度。
        "difficulty": "normal",
        "messages": []
    }

    # 用 get_session_file_name 统一拼路径，编号的格式检查只写一处。
    # with open(...) as f：打开文件，用完自动关闭。
    # "w" 表示写入模式；json.dump 把 Python 字典写成 JSON 存进文件。
    # ensure_ascii=False 让中文直接存中文；indent=2 让文件排版好看。
    session_path = get_session_file_name(session_id)
    with open(session_path, "w", encoding="utf-8") as f:
        json.dump(session_data, f, ensure_ascii=False, indent=2)

    # 返回回执单：data 里装的是新会话编号，前端拿到后会保存起来，
    # 以后每次聊天都带上这个编号，服务器才知道你说的是哪一局。
    return ApiResponse(code=200, message="创建会话成功", data=session_id)


# ============================================================
# 第 11 段 路由：和 AI 聊天 POST /api/chat（全文件最重要的函数）
# 前端发来的 JSON 形如 {"session_id": "2026-12-10_13-40-01_a1b2c3", "message": "守株待兔", "difficulty": "hard"}。
# FastAPI 先按 ChatRequest 模板检查并造好 request 对象，再调用 chat(request)。
# 所以函数一开始，request.session_id 和 request.message 就已经有值了。
# ============================================================
@app.post("/api/chat")
def chat(request: ChatRequest) -> ApiResponse:
    logging.info(f"与AI交互: {request.session_id} : {request.message}")

    # 步骤 1：按编号找到这一局的 JSON 文件，读出之前的聊天记录。
    # 修复 2：get_session_file_name 先检查编号格式。
    # 例如 request.session_id 是 "../secret"，检查不通过会抛 ValueError，
    # 下面接住它，返回 400 和具体原因，而不是让程序去碰 sessions 外面的文件。
    # 修复 3：编号合法但文件不存在时（例如编号写错、会话被删了），
    # 先检查再返回 404 和一句能看懂的话，而不是让 open 抛异常变成 500。
    try:
        session_path = get_session_file_name(request.session_id)
    except ValueError as e:
        return ApiResponse(code=400, message=str(e), data=None)

    if not os.path.exists(session_path):
        return ApiResponse(code=404, message="会话不存在，请先新建会话", data=None)

    # json.load 是 json.dump 的反方向：把文件里的 JSON 读回 Python 字典。
    with open(session_path, "r", encoding="utf-8") as f:
        session_data = json.load(f)

    # 步骤 2（个性化新增）：先检查难度填得对不对，再拼说明书。
    # request.difficulty 只能是 easy / normal / hard 三个值之一，
    # 字典 DIFFICULTY_PROMPTS 里没有这个键，就说明前端填错了，返回 400 并说明原因，
    # 这时不会调用 AI，也不会把这句话写进聊天历史。
    if request.difficulty not in DIFFICULTY_PROMPTS:
        return ApiResponse(code=400, message=f"difficulty 只能填 easy、normal、hard，你填的是：{request.difficulty}", data=None)

    # 把难度那句话拼到说明书后面。例如 difficulty 是 "hard"，
    # system_content 就等于 SYSTEM_PROMPT 加上困难档的出题要求。
    system_content = SYSTEM_PROMPT + "\n\n## 本局难度\n" + DIFFICULTY_PROMPTS[request.difficulty]

    # 步骤 3：拼这次要发给 AI 的完整消息列表。
    # AI 没有记忆，所以每次都要把岗位说明书、全部历史、这次的话一起发过去。
    # role 表示这句话是谁说的：system 是说明书，user 是用户，assistant 是 AI。
    messages = [{"role": "system", "content": system_content}]
    for message in session_data["messages"]:
        messages.append(message)
    messages.append({"role": "user", "content": request.message})

    # 步骤 4：真正调用 DeepSeek。
    # model 是模型名字；stream=False 表示等 AI 全部说完再一次返回；
    # temperature=1.0 控制随机程度，越大回答越放飞。
    logging.info(f"----> 请求的会话信息: {messages}")
    response = client.chat.completions.create(
        model="deepseek-v4-flash",
        messages=messages,
        stream=False,
        temperature=1.0
    )

    # 步骤 5：从 AI 的返回结果里剥出它说的那句话。
    # response.choices[0].message.content 是层层往里取：
    # response 是整个返回对象，choices 是候选回答列表，[0] 取第一个，
    # message 是这条回答，content 是回答的文字内容。
    ai_response = response.choices[0].message.content
    logging.info(f"<---- AI大模型响应的数据: {ai_response}")

    # 步骤 6：更新聊天记录，准备存回文件。
    # messages.pop(0) 把最前面的说明书去掉：说明书每次现加，不需要存进历史。
    # 然后把 AI 这次的回答追加进去。这样历史里只剩 user 和 assistant 交替的对话。
    messages.pop(0)
    messages.append({"role": "assistant", "content": ai_response})
    session_data["messages"] = messages
    # 改动 C：把本次用的难度记回会话文件，前端刷新后能知道这一局现在是什么难度。
    session_data["difficulty"] = request.difficulty
    logging.info(f"更新后的会话信息: {session_data}")

    # 步骤 7：把更新后的记录写回同一个 JSON 文件，覆盖旧内容。
    # 下次用户再说话时，步骤 1 读到的就是包含这次对话的完整历史。
    with open(session_path, "w", encoding="utf-8") as f:
        json.dump(session_data, f, ensure_ascii=False, indent=2)

    # 步骤 8：把 AI 的话装进回执单返回给前端，页面把这句话显示出来。
    return ApiResponse(code=200, message="请求成功", data=ai_response)

# ============================================================
# 第 12 段 路由：列出所有会话 GET /api/sessions
# 读 sessions 文件夹里所有文件名，把 .json 后缀去掉，得到编号列表。
# [file.split(".")[0] for file in session_files] 是列表推导式，
# 等价于用 for 循环逐个处理再收集结果。
# sort(reverse=True) 按编号从大到小排，也就是最新的会话排最前面。
# 编号以时间开头，所以加了随机后缀后，排序仍然按时间先后进行。
# ============================================================
@app.get("/api/sessions")
def get_sessions() -> ApiResponse:
    logging.info("获取会话列表")
    session_files = os.listdir("sessions")

    session_ids = [file.split(".")[0] for file in session_files]
    session_ids.sort(reverse=True)

    return ApiResponse(code=200, message="获取会话列表成功", data=session_ids)


# ============================================================
# 第 13 段 路由：查看某一局的记录 GET /api/sessions/{session_id}
# 网址里的 {session_id} 是路径参数：网址写什么，参数就是什么。
# 例如请求 /api/sessions/2026-12-10_13-40-01_a1b2c3，
# 这里的 session_id 就等于 "2026-12-10_13-40-01_a1b2c3"。
# 作用：打开那个 JSON 文件，把整局记录返回给前端显示。
# 这里也用了修复 2 和修复 3：先校验编号，再检查文件在不在，
# 所以查看不存在的会话会得到 404，而不是 500。
# ============================================================
@app.get("/api/sessions/{session_id}")
def get_session(session_id: str) -> ApiResponse:
    logging.info(f"获取指定的会话信息: {session_id}")
    try:
        session_file = get_session_file_name(session_id)
    except ValueError as e:
        return ApiResponse(code=400, message=str(e), data=None)

    if not os.path.exists(session_file):
        return ApiResponse(code=404, message="会话不存在，请先新建会话", data=None)

    with open(session_file, "r", encoding="utf-8") as f:
        session_data = json.load(f)

    return ApiResponse(code=200, message="获取会话信息成功", data=session_data)


# ============================================================
# 第 14 段 路由：删除某一局 DELETE /api/sessions/{session_id}
# 方法是 DELETE，表示删掉它。找到文件，如果存在就删掉。
# 文件不存在也不报错，直接返回删除成功。
# 编号格式不对时返回 400，避免拿可疑编号去碰 sessions 外面的路径。
# ============================================================
@app.delete("/api/sessions/{session_id}")
def delete_session(session_id: str) -> ApiResponse:
    logging.info(f"删除指定的会话: {session_id}")
    try:
        session_file = get_session_file_name(session_id)
    except ValueError as e:
        return ApiResponse(code=400, message=str(e), data=None)

    if os.path.exists(session_file):
        os.remove(session_file)

    return ApiResponse(code=200, message="删除会话成功", data=None)


# ============================================================
# 第 15 段 异常处理器：出事时的兜底
# 前面任何函数抛了没被接住的异常（比如 AI 调用失败、读写文件失败），
# FastAPI 都会转到这里，而不是直接崩掉或把难看的报错甩给用户。
# 注意：会话不存在、编号格式不对这两种情况已经在路由里提前处理了，
# 不会再走到这里，所以用户能看到 404/400 的具体说明。
# 这里的 request 是 Starlette 的真实 HTTP 请求对象，
# 和 chat() 里的 ChatRequest 不是一回事，只是变量名碰巧都叫 request。
# 这里用 logging.error，所以这条日志在 ERROR 级别下会正常显示。
# 返回给前端的是 code=500 的 JSON，表示服务器内部错误。
# ============================================================
@app.exception_handler(Exception)
def handle_exception(request: Request, exc: Exception):
    logging.error(f"处理异常, 请求路径: {request.url},  捕获到异常: {exc}")
    return JSONResponse(content={"code": 500, "message": "服务器内部错误, 请联系管理员~", "data": None})


# ============================================================
# 第 16 段 启动服务器
# if __name__ == "__main__" 表示：只有直接运行这个文件时才执行下面这行。
# uvicorn 是真正负责监听网络、接收请求的服务器程序，FastAPI 是它上面的应用。
# host="0.0.0.0" 表示监听所有网卡，port=8000 是端口号。
# 执行到这里，程序就停在这里等请求了；之后每次请求都走前面登记好的函数。
# ============================================================
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
