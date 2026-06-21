from dataclasses import dataclass, field
import time


@dataclass
class Segment:
    text: str
    start_ms: int = 0
    end_ms: int = 0
    is_final: bool = True
    created_at: float = field(default_factory=time.time)


@dataclass
class MeetingMemory:
    segments: list[Segment] = field(default_factory=list)
    rolling_summary: str = ""
    max_recent_segments: int = 80

    def append(self, segment: Segment) -> None:
        text = segment.text.strip()
        if text:
            segment.text = text
            self.segments.append(segment)

    def recent_text(self, max_segments: int | None = None) -> str:
        size = max_segments or self.max_recent_segments
        return "\n".join(segment.text for segment in self.segments[-size:])

    def build_context(self) -> str:
        summary = self.rolling_summary.strip() or "暂无滚动摘要。"
        recent = self.recent_text().strip() or "暂无会议原文。"
        return f"【会议滚动摘要】\n{summary}\n\n【最近会议原文】\n{recent}"
