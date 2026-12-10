# 成语谜盒

一个成语猜谜小游戏，我用 FastAPI + DeepSeek 做的。AI 出成语谜，你来猜，它会判对错、给提示。每一局是一个会话，聊天记录会存下来，关掉页面再打开还能接着看。

## 怎么运行

```bash
pip install -r requirements.txt
export DEEPSEEK_API_KEY="你的密钥"   # Windows PowerShell: $env:DEEPSEEK_API_KEY="你的密钥"
python3 main.py
```

然后浏览器打开 http://localhost:8000 ，点新建游戏，左侧选难度就可以开始了。

## 玩法

- 三档难度：简单、普通、困难。难度会写进给 AI 的提示词里，出题深浅不一样。
- 每局的难度会记在会话文件里，列表里能看到。

## 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/` | 游戏页面 |
| POST | `/api/sessions` | 新建会话 |
| POST | `/api/chat` | 发消息，参数 `{session_id, message, difficulty}`，difficulty 不填默认 normal |
| GET | `/api/sessions` | 会话列表 |
| GET | `/api/sessions/{session_id}` | 看某个会话的记录 |
| DELETE | `/api/sessions/{session_id}` | 删除会话 |

返回格式统一是 `{code, message, data}`。会话不存在返回 404，难度填错返回 400。

## 一些实现细节

- 会话存在 `sessions/` 文件夹里，一个会话一个 JSON 文件，文件名就是 session_id。
- session_id 用时间加随机后缀生成，同一秒开两局也不会撞名。
- 读文件前先校验 session_id 的格式，防止有人用 `../` 跳到别的文件夹。
- 聊天时把系统提示词、历史记录和新消息拼在一起发给 DeepSeek，回复再写回会话文件。

## 目录

- `main.py`：后端，路由、会话读写、调 AI 都在这里
- `static/`：前端页面（index.html、app.js、style.css）
