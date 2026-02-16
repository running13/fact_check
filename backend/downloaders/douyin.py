import os

import yt_dlp

from backend.downloaders.base import Downloader
from backend.models.download import AudioDownloadResult


class DouyinDownloader(Downloader):
    """抖音下载器：优先使用解析 API，回退到 cookie + yt-dlp"""

    cookie_domain = ".douyin.com"
    platform = "douyin"

    def _download_via_ytdlp(
        self, video_url: str, video_id: str, output_dir: str, output_path: str
    ) -> AudioDownloadResult:
        ydl_opts = {
            "format": "bestaudio/best",
            "outtmpl": os.path.join(output_dir, f"{video_id}.%(ext)s"),
            "postprocessors": [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }],
            "quiet": True,
            "no_warnings": True,
        }
        ydl_opts = self._apply_cookies(ydl_opts)

        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(video_url, download=True)

        return AudioDownloadResult(
            file_path=output_path,
            title=info.get("title", ""),
            duration=info.get("duration", 0),
            platform="douyin",
            video_id=video_id,
            cover_url=info.get("thumbnail", ""),
            description=info.get("description", ""),
        )
