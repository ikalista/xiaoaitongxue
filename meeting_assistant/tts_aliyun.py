from collections.abc import AsyncIterator
import asyncio
import base64
import threading
import time

import dashscope
from dashscope.audio.qwen_tts_realtime import (
    AudioFormat,
    QwenTtsRealtime,
    QwenTtsRealtimeCallback,
)

from .config import Settings, require_dashscope_api_key


TtsQueueItem = bytes | None | Exception


class _TtsCallback(QwenTtsRealtimeCallback):
    def __init__(self, loop: asyncio.AbstractEventLoop, queue: asyncio.Queue[TtsQueueItem]):
        super().__init__()
        self.loop = loop
        self.queue = queue
        self.done = threading.Event()

    def on_event(self, response) -> None:
        try:
            event_type = response.get("type")
            if event_type == "response.audio.delta":
                audio = base64.b64decode(response.get("delta", ""))
                self._put(audio)
            elif event_type in {"response.done", "session.finished"}:
                self.done.set()
                self._put(None)
        except Exception as exc:
            self.done.set()
            self._put(exc)

    def _put(self, item: TtsQueueItem) -> None:
        self.loop.call_soon_threadsafe(self.queue.put_nowait, item)


class BailianTtsClient:
    def __init__(self, settings: Settings):
        require_dashscope_api_key(settings)
        self.settings = settings

    async def synthesize_stream(self, text: str) -> AsyncIterator[bytes]:
        queue: asyncio.Queue[TtsQueueItem] = asyncio.Queue()
        loop = asyncio.get_running_loop()
        callback = _TtsCallback(loop, queue)

        def produce() -> None:
            try:
                dashscope.api_key = self.settings.dashscope_api_key
                client = QwenTtsRealtime(
                    model=self.settings.tts_model,
                    callback=callback,
                    url=self.settings.realtime_url,
                )
                client.connect()
                client.update_session(
                    voice=self.settings.tts_voice,
                    response_format=AudioFormat.PCM_24000HZ_MONO_16BIT,
                    mode="server_commit",
                )
                for chunk in _split_text(text):
                    client.append_text(chunk)
                    time.sleep(0.05)
                client.finish()
                callback.done.wait(timeout=30)
            except Exception as exc:
                callback._put(exc)
                callback._put(None)

        producer = asyncio.create_task(asyncio.to_thread(produce))
        try:
            while True:
                item = await queue.get()
                if item is None:
                    break
                if isinstance(item, Exception):
                    raise item
                yield item
        finally:
            await producer


def _split_text(text: str, max_len: int = 40) -> list[str]:
    normalized = text.strip()
    if not normalized:
        return ["会议记录里没有明确提到。"]
    return [normalized[index : index + max_len] for index in range(0, len(normalized), max_len)]
