from dataclasses import dataclass, field


@dataclass
class TranscriptSegment:
    start: float
    end: float
    text: str


@dataclass
class TranscriptResult:
    language: str
    full_text: str
    segments: list[TranscriptSegment] = field(default_factory=list)

    @property
    def timestamped_text(self) -> str:
        """Format segments as timestamped text, e.g. [01:23] 文本内容.

        Uses [MM:SS] for videos < 1h, [HH:MM:SS] for >= 1h.
        Falls back to full_text if no segments available.
        """
        if not self.segments:
            return self.full_text

        max_time = max(s.end for s in self.segments) if self.segments else 0
        use_hours = max_time >= 3600

        lines = []
        for seg in self.segments:
            total_seconds = int(seg.start)
            if use_hours:
                h = total_seconds // 3600
                m = (total_seconds % 3600) // 60
                s = total_seconds % 60
                timestamp = f"[{h:02d}:{m:02d}:{s:02d}]"
            else:
                m = total_seconds // 60
                s = total_seconds % 60
                timestamp = f"[{m:02d}:{s:02d}]"
            lines.append(f"{timestamp} {seg.text}")

        return "\n".join(lines)
