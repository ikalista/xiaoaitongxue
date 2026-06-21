import asyncio

from meeting_assistant.memory import MeetingMemory
from meeting_assistant.state_machine import AssistantSession, State


class FakeLlm:
    async def answer(self, context: str, question: str) -> str:
        return f"回答：{question}"


class FakeTts:
    async def synthesize_stream(self, text: str):
        yield b"audio"


def run(coro):
    return asyncio.run(coro)


def make_session(wait_seconds: float = 0.05, question_delay: float = 0.02):
    events = []
    audio_chunks = []

    async def send_event(payload: dict) -> None:
        events.append(payload)

    async def send_audio(audio: bytes) -> None:
        audio_chunks.append(audio)

    session = AssistantSession(
        memory=MeetingMemory(),
        llm=FakeLlm(),
        tts=FakeTts(),
        send_event=send_event,
        send_audio=send_audio,
        wake_word="小黄同学",
        wait_seconds=wait_seconds,
        question_commit_delay_seconds=question_delay,
    )
    return session, events, audio_chunks


def event_texts(events, event_type):
    return [event["text"] for event in events if event["type"] == event_type]


def test_wake_prompt_keeps_waiting_after_frontend_playback_finishes():
    async def scenario():
        session, events, _ = make_session()

        await session.on_asr_final("小黄同学。")
        assert session.state == State.WAITING_QUESTION
        assert "嗯哼" in event_texts(events, "tts.start")

        await session.on_frontend_tts_state(True)
        await session.on_frontend_tts_state(False)
        assert session.state == State.WAITING_QUESTION

        await session.on_asr_final("可以介绍一下大模型 QA 相关的知识吗？")
        await asyncio.sleep(0.04)

        assert event_texts(events, "assistant.question") == [
            "可以介绍一下大模型 QA 相关的知识吗"
        ]
        assert "可以介绍一下大模型 QA 相关的知识吗？" not in event_texts(
            events, "transcript.final"
        )

    run(scenario())


def test_question_fragments_after_wake_are_merged_before_answering():
    async def scenario():
        session, events, _ = make_session(question_delay=0.03)

        await session.on_asr_final("小黄同学。")
        await session.on_asr_final("你对于刚刚")
        await asyncio.sleep(0.01)
        await session.on_asr_final("大模型 QA 有什么见解？")
        await asyncio.sleep(0.05)

        assert event_texts(events, "assistant.question") == [
            "你对于刚刚大模型 QA 有什么见解"
        ]

    run(scenario())


def test_inline_wake_word_question_is_not_shown_as_meeting_transcript():
    async def scenario():
        session, events, _ = make_session()

        await session.on_asr_final("小黄同学，可以总结一下刚刚聊了什么吗？")
        await asyncio.sleep(0.04)

        assert event_texts(events, "assistant.question") == [
            "可以总结一下刚刚聊了什么吗"
        ]
        assert not event_texts(events, "transcript.final")

    run(scenario())


def test_regular_meeting_text_is_transcribed_and_does_not_wake():
    async def scenario():
        session, events, _ = make_session()

        await session.on_asr_final("小王同学，可以开始了吗？")

        assert session.state == State.PASSIVE_LISTENING
        assert event_texts(events, "transcript.final") == ["小王同学，可以开始了吗？"]
        assert [segment.text for segment in session.memory.segments] == [
            "小王同学，可以开始了吗？"
        ]
        assert not event_texts(events, "assistant.question")

    run(scenario())


def test_partial_wake_then_final_inline_question_answers_once():
    async def scenario():
        session, events, _ = make_session()

        await session.on_asr_partial("呃，小黄同学")
        assert session.state == State.WAITING_QUESTION

        await session.on_asr_final("呃，小黄同学，可以介绍一下大模型 QA 吗？")
        await asyncio.sleep(0.04)

        assert event_texts(events, "assistant.question") == [
            "可以介绍一下大模型 QA 吗"
        ]
        assert "呃，小黄同学，可以介绍一下大模型 QA 吗？" not in event_texts(
            events, "transcript.final"
        )

    run(scenario())


def test_wake_without_question_runs_two_timeout_prompts_then_returns_passive():
    async def scenario():
        session, events, _ = make_session(wait_seconds=0.02)

        await session.on_asr_final("小黄同学。")
        await asyncio.sleep(0.06)

        tts_texts = event_texts(events, "tts.start")
        assert tts_texts == ["嗯哼", "还有什么问题吗？", "没有我就退下啦"]
        assert session.state == State.PASSIVE_LISTENING

    run(scenario())


def test_question_during_second_wait_is_answered_not_transcribed_as_meeting():
    async def scenario():
        session, events, _ = make_session(wait_seconds=0.02)

        await session.on_asr_final("小黄同学。")
        await asyncio.sleep(0.03)
        assert session.state == State.SECOND_WAIT

        await session.on_asr_final("刚刚提到了什么内容？")
        await asyncio.sleep(0.04)

        assert event_texts(events, "assistant.question") == ["刚刚提到了什么内容"]
        assert "刚刚提到了什么内容？" not in event_texts(events, "transcript.final")

    run(scenario())


def test_tts_playback_echo_is_ignored_and_not_added_to_memory():
    async def scenario():
        session, events, _ = make_session()

        await session.on_asr_final("今天我们聊大模型 QA。")
        await session.on_frontend_tts_state(True)
        await session.on_asr_final("嗯哼")
        await session.on_frontend_tts_state(False)

        assert event_texts(events, "transcript.final") == ["今天我们聊大模型 QA。"]
        assert [segment.text for segment in session.memory.segments] == [
            "今天我们聊大模型 QA。"
        ]

    run(scenario())
