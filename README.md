# 成语谜盒

FastAPI + DeepSeek 的成语猜谜游戏：AI 按你选的难度出成语谜，你来猜，AI 判对错、给提示。游戏记录按会话保存，可随时回顾。

## 运行方法

```bash
pip install -r requirements.txt
export DEEPSEEK_API_KEY="你的密钥"   # Windows PowerShell: $env:DEEPSEEK_API_KEY="你的密钥"
python3 main.py
```

浏览器打开 http://localhost:8000 ，点「新建游戏」开始，在左侧选本局难度（简单 / 普通 / 困难）。

## 接口一览

| 方法 | 路径 | 作用 |
|---|---|---|
| GET | `/` | 游戏首页 |
| POST | `/api/sessions` | 新建会话，返回 session_id |
| POST | `/api/chat` | 发消息，请求体 `{session_id, message, difficulty}`，difficulty 可不填（默认 normal） |
| GET | `/api/sessions` | 会话列表 |
| GET | `/api/sessions/{session_id}` | 读取指定会话 |
| DELETE | `/api/sessions/{session_id}` | 删除指定会话 |

统一返回 `{code, message, data}`：会话不存在 code=404，difficulty 填错 code=400。

## 我的改动（相对课程版「汉字谜盒」）

- 主题从猜单个汉字换成猜成语，提示词重写为成语出题与判题规则
- 新增三档难度：请求模型加 `difficulty` 字段（带默认值，旧请求兼容），后端按难度组装提示词，非法难度直接返回 400 且不调用 AI
- 会话文件记录本局难度
- 修复三个问题：同一秒新建会话编号撞车（加随机后缀）、session_id 路径穿越（白名单校验）、会话不存在只报 500（改为明确 404）
- 前端加难度下拉框，聊天请求带上 difficulty

## 项目结构

- `main.py`：后端全部逻辑（路由、会话文件读写、DeepSeek 调用）
- `static/`：前端页面（index.html / app.js / style.css）
- 会话数据运行时生成在 `sessions/`（已 gitignore）
