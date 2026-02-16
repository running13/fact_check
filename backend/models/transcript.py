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
