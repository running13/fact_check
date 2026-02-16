from dataclasses import dataclass


@dataclass
class AudioDownloadResult:
    file_path: str
    title: str
    duration: float
    platform: str
    video_id: str
    cover_url: str = ""
    description: str = ""
