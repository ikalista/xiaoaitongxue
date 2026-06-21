from collections.abc import AsyncIterator
import asyncio
import base64

import dashscope
from dashscope.audio.qwen_omni import (
    MultiModality,
    OmniRealtimeCallback,
    OmniRealtimeConversation,
)
from dashscope.audio.qwen_omni.omni_realtime import TranscriptionParams

from .config import Settings, require_dashscope_api_key


AsrEvent = tuple[str, str]


class _AsrCallback(OmniRealtimeCallback):
    def __init__(self, loop: asyncio.AbstractEventLoop, queue: asyncio.Queue[AsrEvent]):
        self.loop = loop
        self.queue = queue

    def on_event(self, response):
        event_type = response.get("type")
        if event_type == "conversation.item.input_audio_transcription.completed":
            self._put(("final", response.get("transcript", "")))
        elif event_type == "conversation.item.input_audio_transcription.text":
            text = response.get("text") or response.get("stash") or ""
            self._put(("partial", str(text)))

    def _put(self, event: AsrEvent) -> None:
        self.loop.call_soon_threadsafe(self.queue.put_nowait, event)


class BailianAsrClient:
    def __init__(self, settings: Settings):
        require_dashscope_api_key(settings)
        self.settings = settings
        self.queue: asyncio.Queue[AsrEvent] = asyncio.Queue()
        self.conversation: OmniRealtimeConversation | None = None

    async def start(self) -> None:
        dashscope.api_key = self.settings.dashscope_api_key
        loop = asyncio.get_running_loop()
        callback = _AsrCallback(loop, self.queue)
        self.conversation = OmniRealtimeConversation(
            model=self.settings.asr_model,
            url=self.settings.realtime_url,
            callback=callback,
        )

        await asyncio.to_thread(self.conversation.connect)
        params = TranscriptionParams(
            language="zh",
            sample_rate=self.settings.asr_sample_rate,
            input_audio_format="pcm",
        )
        await asyncio.to_thread(
            self.conversation.update_session,
            output_modalities=[MultiModality.TEXT],
            enable_input_audio_transcription=True,
            enable_turn_detection=True,
            turn_detection_type="server_vad",
            turn_detection_silence_duration_ms=self.settings.asr_vad_silence_duration_ms,
            transcription_params=params,
        )

    async def send_audio(self, audio: bytes) -> None:
        if not self.conversation:
            return
        audio_b64 = base64.b64encode(audio).decode("ascii")
        await asyncio.to_thread(self.conversation.append_audio, audio_b64)

    async def events(self) -> AsyncIterator[AsrEvent]:
        while True:
            yield await self.queue.get()

    async def close(self) -> None:
        if not self.conversation:
            return
        conversation = self.conversation
        self.conversation = None
        try:
            await asyncio.to_thread(conversation.end_session)
        finally:
            await asyncio.to_thread(conversation.close)
