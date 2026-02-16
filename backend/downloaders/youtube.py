import os

import yt_dlp

from backend.downloaders.base import Downloader
from backend.models.download import AudioDownloadResult
from backend.models.transcript import TranscriptResult, TranscriptSegment


class YoutubeDownloader(Downloader):

    platform = "youtube"

    def _apply_cookies(self, ydl_opts: dict) -> dict:
        if self.cookies:
            ydl_opts["http_headers"] = {
                **ydl_opts.get("http_headers", {}),
                "Cookie": self.cookies,
            }
        return ydl_opts

    def _download_via_ytdlp(
        self, video_url: str, video_id: str, output_dir: str, output_path: str
    ) -> AudioDownloadResult:
        ydl_opts = {
            "format": "bestaudio[ext=m4a]/bestaudio/best",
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
            platform="youtube",
            video_id=video_id,
            cover_url=info.get("thumbnail", ""),
            description=info.get("description", ""),
        )

    def download_subtitles(self, video_url: str, output_dir: str) -> TranscriptResult | None:
        ydl_opts = {
            "writesubtitles": True,
            "writeautomaticsub": True,
            "subtitleslangs": ["en", "zh-Hans", "zh"],
            "subtitlesformat": "json3",
            "skip_download": True,
            "quiet": True,
            "no_warnings": True,
        }
        ydl_opts = self._apply_cookies(ydl_opts)

        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(video_url, download=False)

        subtitles = info.get("subtitles", {}) or {}
        auto_captions = info.get("automatic_captions", {}) or {}

        for lang in ["en", "zh-Hans", "zh"]:
            for source in [subtitles, auto_captions]:
                if lang in source:
                    for entry in source[lang]:
                        if entry.get("ext") == "json3":
                            return self._parse_json3_subtitle(entry, lang)
        return None

    def _parse_json3_subtitle(self, entry: dict, language: str) -> TranscriptResult | None:
        try:
            import httpx
            resp = httpx.get(entry["url"])
            data = resp.json()
            segments = []
            texts = []
            for event in data.get("events", []):
                if "segs" not in event:
                    continue
                text = "".join(seg.get("utf8", "") for seg in event["segs"]).strip()
                if not text:
                    continue
                start = event.get("tStartMs", 0) / 1000.0
                duration = event.get("dDurationMs", 0) / 1000.0
                segments.append(TranscriptSegment(start=start, end=start + duration, text=text))
                texts.append(text)
            if not segments:
                return None
            return TranscriptResult(language=language, full_text=" ".join(texts), segments=segments)
        except Exception:
            return None
