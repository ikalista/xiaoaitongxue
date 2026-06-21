# 小黄同学会议助手

一个基于 FastAPI WebSocket 的会议语音助手示例，集成阿里云百炼 DashScope 的实时 ASR、LLM 和 TTS 能力。前端通过浏览器麦克风采集音频，后端负责语音识别、唤醒词状态管理、问答生成和语音播报。

## 功能

- 浏览器端实时录音和播放语音回复
- 唤醒词触发，默认唤醒词为 `小黄同学`
- 实时语音识别、问题整理、LLM 回答和 TTS 合成
- 面向状态机逻辑的单元测试

## 环境要求

- Python 3.10+
- DashScope API Key

## 安装

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 配置

```bash
cp .env.example .env
```

编辑 `.env`，填入真实的 `DASHSCOPE_API_KEY`。`.env` 已被 `.gitignore` 忽略，不要提交真实密钥。

## 运行

```bash
uvicorn meeting_assistant.app:app --reload
```

启动后访问 `http://127.0.0.1:8000`。

## 测试

```bash
make test
```
