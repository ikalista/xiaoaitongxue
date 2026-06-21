from dataclasses import dataclass
from functools import lru_cache
import os

from dotenv import load_dotenv


load_dotenv()


@dataclass(frozen=True)
class Settings:
    dashscope_api_key: str
    realtime_url: str
    openai_base_url: str
    asr_model: str
    llm_model: str
    tts_model: str
    tts_voice: str
    wake_word: str
    asr_sample_rate: int = 16000
    tts_sample_rate: int = 24000
    wait_seconds: int = 5
    asr_vad_silence_duration_ms: int = 700
    question_commit_delay_seconds: float = 1.4


@lru_cache
def get_settings() -> Settings:
    return Settings(
        dashscope_api_key=os.getenv("DASHSCOPE_API_KEY", ""),
        realtime_url=os.getenv(
            "DASHSCOPE_REALTIME_URL",
            "wss://dashscope.aliyuncs.com/api-ws/v1/realtime",
        ),
        openai_base_url=os.getenv(
            "DASHSCOPE_OPENAI_BASE_URL",
            "https://dashscope.aliyuncs.com/compatible-mode/v1",
        ),
        asr_model=os.getenv("ASR_MODEL", "qwen3-asr-flash-realtime"),
        llm_model=os.getenv("LLM_MODEL", "qwen3.6-flash"),
        tts_model=os.getenv("TTS_MODEL", "qwen3-tts-flash-realtime"),
        tts_voice=os.getenv("TTS_VOICE", "Cherry"),
        wake_word=os.getenv("WAKE_WORD", "小黄同学"),
        asr_vad_silence_duration_ms=int(os.getenv("ASR_VAD_SILENCE_DURATION_MS", "700")),
        question_commit_delay_seconds=float(os.getenv("QUESTION_COMMIT_DELAY_SECONDS", "1.4")),
    )


def require_dashscope_api_key(settings: Settings) -> None:
    if not settings.dashscope_api_key:
        raise RuntimeError("请先设置 DASHSCOPE_API_KEY 环境变量。")
