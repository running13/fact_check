import logging
import os
import subprocess
import tempfile
from abc import ABC, abstractmethod

import httpx

from backend.config import get_settings
from backend.models.download import AudioDownloadResult
from backend.models.transcript import TranscriptResult

logger = logging.getLogger(__name__)


def _to_netscape_cookies(cookie_str: str, domain: str) -> str:
    """Convert a 'key=val; key2=val2' cookie string to Netscape cookie file format."""
    lines = ["# Netscape HTTP Cookie File"]
    for pair in cookie_str.split(";"):
        pair = pair.strip()
        if not pair or "=" not in pair:
            continue
        name, value = pair.split("=", 1)
        lines.append(f"{domain}\tTRUE\t/\tFALSE\t0\t{name.strip()}\t{value.strip()}")
    return "\n".join(lines) + "\n"


class Downloader(ABC):
    # Cookie domain for Netscape format, override in subclasses
    cookie_domain: str = ""
    # Platform name, override in subclasses
    platform: str = ""

    def __init__(self, cookies: str = ""):
        self.cookies = cookies

    def _apply_cookies(self, ydl_opts: dict) -> dict:
        """Write cookie string to a temp Netscape cookie file for yt-dlp."""
        if not self.cookies or not self.cookie_domain:
            return ydl_opts
        tmp = tempfile.NamedTemporaryFile(
            mode="w", suffix=".txt", delete=False, prefix="cookies_"
        )
        tmp.write(_to_netscape_cookies(self.cookies, self.cookie_domain))
        tmp.close()
        ydl_opts["cookiefile"] = tmp.name
        return ydl_opts

    @abstractmethod
    def _download_via_ytdlp(
        self, video_url: str, video_id: str, output_dir: str, output_path: str
    ) -> AudioDownloadResult:
        """使用 yt-dlp 下载音频（子类实现）"""
        pass

    def download_audio(self, video_url: str, output_dir: str) -> AudioDownloadResult:
        """下载音频：优先使用解析 API，失败则回退到 yt-dlp"""
        from backend.utils.url_parser import extract_video_id

        video_id = extract_video_id(video_url, self.platform)
        output_path = os.path.join(output_dir, f"{video_id}.mp3")

        settings = get_settings()
        # 优先使用解析 API
        if settings.VIDEO_API_URL and settings.VIDEO_API_CLIENT_ID and settings.VIDEO_API_SECRET_KEY:
            try:
                return self._download_via_api(video_url, video_id, output_dir, output_path, settings)
            except Exception as e:
                logger.warning("%s 解析 API 失败，回退到 yt-dlp: %s", self.platform, e)

        # 回退到 yt-dlp
        return self._download_via_ytdlp(video_url, video_id, output_dir, output_path)

    def _download_via_api(
        self, video_url: str, video_id: str, output_dir: str, output_path: str, settings
    ) -> AudioDownloadResult:
        """通过第三方解析 API 获取视频直链，再下载转 mp3"""
        api_url = (
            f"{settings.VIDEO_API_URL}"
            f"/{settings.VIDEO_API_SECRET_KEY}"
            f"/{settings.VIDEO_API_CLIENT_ID}"
            f"/?url={video_url}"
        )

        resp = httpx.get(api_url, timeout=30, follow_redirects=True)
        resp.raise_for_status()
        data = resp.json()

        if data.get("code") != 200:
            raise RuntimeError(f"解析 API 返回错误: {data.get('msg', data)}")

        video_data = data.get("data", {})
        download_url = video_data.get("url", "")
        if not download_url:
            raise RuntimeError(f"解析 API 未返回视频地址: {data}")

        title = video_data.get("title", "")
        cover_url = video_data.get("cover", "")

        # 下载视频文件
        video_path = os.path.join(output_dir, f"{video_id}.mp4")
        with httpx.stream("GET", download_url, timeout=120, follow_redirects=True) as stream:
            stream.raise_for_status()
            with open(video_path, "wb") as f:
                for chunk in stream.iter_bytes(chunk_size=65536):
                    f.write(chunk)

        # ffmpeg 转 mp3
        subprocess.run(
            ["ffmpeg", "-y", "-i", video_path, "-vn",
             "-acodec", "libmp3lame", "-q:a", "2", output_path],
            check=True, capture_output=True,
        )
        duration = self._get_duration(output_path)

        # 清理视频文件
        try:
            os.remove(video_path)
        except OSError:
            pass

        return AudioDownloadResult(
            file_path=output_path,
            title=title,
            duration=duration,
            platform=self.platform,
            video_id=video_id,
            cover_url=cover_url,
            description="",
        )

    @staticmethod
    def _get_duration(audio_path: str) -> float:
        """用 ffprobe 获取音频时长"""
        try:
            result = subprocess.run(
                ["ffprobe", "-v", "quiet", "-show_entries",
                 "format=duration", "-of", "csv=p=0", audio_path],
                capture_output=True, text=True, check=True,
            )
            return float(result.stdout.strip())
        except Exception:
            return 0

    def download_subtitles(self, video_url: str, output_dir: str) -> TranscriptResult | None:
        """尝试获取平台字幕（可选实现）。有字幕则可跳过 Whisper 转写。"""
        return None
