from collections.abc import Awaitable, Callable
from enum import Enum
import asyncio

from .memory import MeetingMemory, Segment


class State(str, Enum):
    PASSIVE_LISTENING = "passive_listening"
    WAITING_QUESTION = "waiting_question"
    SECOND_WAIT = "second_wait"
    ANSWERING = "answering"
    SPEAKING = "speaking"


SendEvent = Callable[[dict], Awaitable[None]]
SendAudio = Callable[[bytes], Awaitable[None]]


class AssistantSession:
    def __init__(
        self,
        *,
        memory: MeetingMemory,
        llm,
        tts,
        send_event: SendEvent,
        send_audio: SendAudio,
        wake_word: str,
        wait_seconds: int = 5,
        question_commit_delay_seconds: float = 1.4,
    ):
        self.state = State.PASSIVE_LISTENING
        self.memory = memory
        self.llm = llm
        self.tts = tts
        self.send_event = send_event
        self.send_audio = send_audio
        self.wake_word = wake_word
        self.wait_seconds = wait_seconds
        self.wait_task: asyncio.Task | None = None
        self.question_commit_delay_seconds = question_commit_delay_seconds
        self.question_parts: list[str] = []
        self.question_task: asyncio.Task | None = None
        self.tts_playback_active = False

    async def set_state(self, state: State) -> None:
        self.state = state
        await self.send_event({"type": "state.changed", "state": state.value})

    async def on_asr_partial(self, text: str) -> None:
        if text:
            await self.send_event({"type": "transcript.partial", "text": text})
        if self.state == State.PASSIVE_LISTENING and self.wake_word in text:
            await self.set_state(State.WAITING_QUESTION)
            self._start_timer(self.on_first_timeout)

    async def on_asr_final(self, text: str) -> None:
        text = text.strip()
        if not text:
            return

        if self.state == State.SPEAKING or self.tts_playback_active:
            return

        self.memory.append(Segment(text=text))

        if self.state == State.PASSIVE_LISTENING:
            if self.wake_word in text:
                question = self._extract_after_wake_word(text)
                if question:
                    await self.set_state(State.WAITING_QUESTION)
                    self._queue_question_part(question)
                else:
                    await self.send_event({"type": "transcript.final", "text": text})
                    await self.say("嗯哼")
                    await self.set_state(State.WAITING_QUESTION)
                    self._start_timer(self.on_first_timeout)
            else:
                await self.send_event({"type": "transcript.final", "text": text})
            return

        if self.state in {State.WAITING_QUESTION, State.SECOND_WAIT}:
            if self.wake_word in text:
                question = self._extract_after_wake_word(text)
                if not question:
                    await self.send_event({"type": "transcript.final", "text": text})
                    self._cancel_timer()
                    await self.say("嗯哼")
                    await self.set_state(State.WAITING_QUESTION)
                    self._start_timer(self.on_first_timeout)
                    return
            else:
                question = self._clean_question(text)

            if question:
                self._cancel_timer()
                self._queue_question_part(question)
            else:
                await self.send_event({"type": "transcript.final", "text": text})

    async def on_frontend_tts_state(self, playing: bool) -> None:
        self.tts_playback_active = playing

    async def on_first_timeout(self) -> None:
        if self.state == State.WAITING_QUESTION:
            await self.say("还有什么问题吗？")
            await self.set_state(State.SECOND_WAIT)
            self._start_timer(self.on_second_timeout)

    async def on_second_timeout(self) -> None:
        if self.state == State.SECOND_WAIT:
            await self.say("没有我就退下啦")
            await self.set_state(State.PASSIVE_LISTENING)

    async def answer(self, question: str) -> None:
        self._cancel_timer()
        self._cancel_question_timer()
        self.question_parts.clear()
        await self.set_state(State.ANSWERING)
        await self.send_event({"type": "assistant.question", "text": question})

        context = self.memory.build_context()
        answer_text = await self.llm.answer(context=context, question=question)
        await self.send_event({"type": "assistant.answer", "text": answer_text})

        await self.say(answer_text)
        await self.set_state(State.PASSIVE_LISTENING)

    async def say(self, text: str) -> None:
        await self.set_state(State.SPEAKING)
        await self.send_event({"type": "tts.start", "text": text})
        async for audio_chunk in self.tts.synthesize_stream(text):
            await self.send_audio(audio_chunk)
        await self.send_event({"type": "tts.end"})

    def _extract_after_wake_word(self, text: str) -> str:
        question = text.split(self.wake_word, 1)[1]
        return self._clean_question(question)

    def _clean_question(self, text: str) -> str:
        return text.strip(" \t\r\n，,。？?！!：:")

    def _start_timer(self, callback: Callable[[], Awaitable[None]]) -> None:
        self._cancel_timer()

        async def wait_and_call() -> None:
            try:
                await asyncio.sleep(self.wait_seconds)
                await callback()
            except asyncio.CancelledError:
                return

        self.wait_task = asyncio.create_task(wait_and_call())

    def _cancel_timer(self) -> None:
        if self.wait_task and not self.wait_task.done():
            self.wait_task.cancel()
        self.wait_task = None

    def _queue_question_part(self, text: str) -> None:
        self.question_parts.append(text)
        self._cancel_question_timer()

        async def wait_and_answer() -> None:
            try:
                await asyncio.sleep(self.question_commit_delay_seconds)
                question = self._merge_question_parts()
                if question:
                    await self.answer(question)
            except asyncio.CancelledError:
                return

        self.question_task = asyncio.create_task(wait_and_answer())

    def _cancel_question_timer(self) -> None:
        current_task = asyncio.current_task()
        if self.question_task and self.question_task is not current_task and not self.question_task.done():
            self.question_task.cancel()
        self.question_task = None

    def _merge_question_parts(self) -> str:
        merged = "".join(part.strip() for part in self.question_parts if part.strip())
        return self._clean_question(merged)
