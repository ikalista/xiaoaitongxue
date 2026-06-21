import asyncio
import base64
import json
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .asr_aliyun import BailianAsrClient
from .config import get_settings
from .llm_aliyun import BailianLlmClient
from .memory import MeetingMemory
from .state_machine import AssistantSession
from .tts_aliyun import BailianTtsClient


BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

app = FastAPI(title="小黄同学会议助手")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
async def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.websocket("/ws/meeting")
async def meeting_ws(websocket: WebSocket):
    await websocket.accept()

    settings = get_settings()
    send_lock = asyncio.Lock()

    async def send_event(payload: dict) -> None:
        try:
            async with send_lock:
                await websocket.send_text(json.dumps(payload, ensure_ascii=False))
        except RuntimeError:
            # The browser may have already closed the socket; cleanup will happen in finally.
            return

    async def send_audio(audio: bytes) -> None:
        await send_event(
            {
                "type": "tts.audio",
                "encoding": "pcm_s16le",
                "sample_rate": settings.tts_sample_rate,
                "data": base64.b64encode(audio).decode("ascii"),
            }
        )

    if not settings.dashscope_api_key:
        await send_event({"type": "error", "message": "请先设置 DASHSCOPE_API_KEY 环境变量。"})
        await websocket.close()
        return

    memory = MeetingMemory()
    asr = BailianAsrClient(settings)
    llm = BailianLlmClient(settings)
    tts = BailianTtsClient(settings)
    session = AssistantSession(
        memory=memory,
        llm=llm,
        tts=tts,
        send_event=send_event,
        send_audio=send_audio,
        wake_word=settings.wake_word,
        wait_seconds=settings.wait_seconds,
        question_commit_delay_seconds=settings.question_commit_delay_seconds,
    )

    async def consume_asr_events() -> None:
        async for kind, text in asr.events():
            if kind == "partial":
                await session.on_asr_partial(text)
            elif kind == "final":
                await session.on_asr_final(text)

    asr_task: asyncio.Task | None = None
    try:
        await send_event({"type": "state.changed", "state": session.state.value})
        await asr.start()
        asr_task = asyncio.create_task(consume_asr_events())
        await send_event({"type": "ready"})

        while True:
            message = await websocket.receive()
            if message.get("type") == "websocket.disconnect":
                break

            if message.get("bytes") is not None:
                await asr.send_audio(message["bytes"])
                continue

            if message.get("text"):
                await _handle_client_event(session, message["text"])

    except WebSocketDisconnect:
        return
    except RuntimeError as exc:
        if "disconnect" in str(exc).lower():
            return
        await send_event({"type": "error", "message": str(exc)})
    except Exception as exc:
        await send_event({"type": "error", "message": str(exc)})
    finally:
        if asr_task:
            asr_task.cancel()
        await asr.close()


async def _handle_client_event(session: AssistantSession, raw: str) -> None:
    try:
        event = json.loads(raw)
    except json.JSONDecodeError:
        return

    if event.get("type") == "tts.playback":
        await session.on_frontend_tts_state(bool(event.get("playing")))
