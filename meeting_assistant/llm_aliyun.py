from openai import AsyncOpenAI

from .config import Settings, require_dashscope_api_key


SYSTEM_PROMPT = """你是会议小助手，请根据会议内容回答用户问题。

要求：
1. 只基于会议记录回答，不要编造。
2. 如果会议记录没有提到，明确说“会议记录里没有明确提到”。
3. 回答尽量简短，适合语音播报。
4. 如果涉及多人观点，请区分“谁说的”。
"""


class BailianLlmClient:
    def __init__(self, settings: Settings):
        require_dashscope_api_key(settings)
        self.settings = settings
        self.client = AsyncOpenAI(
            api_key=settings.dashscope_api_key,
            base_url=settings.openai_base_url,
        )

    async def answer(self, context: str, question: str) -> str:
        response = await self.client.chat.completions.create(
            model=self.settings.llm_model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": (
                        f"{context}\n\n"
                        f"【用户问题】\n{question}\n\n"
                        "请直接给出适合语音播报的简短回答。"
                    ),
                },
            ],
            temperature=0.2,
        )
        content = response.choices[0].message.content or ""
        return content.strip() or "会议记录里没有明确提到。"
