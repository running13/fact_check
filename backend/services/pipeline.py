import asyncio
import json
import os
from typing import Callable

from backend.config import get_settings
from backend.downloaders import get_downloader
from backend.models.download import AudioDownloadResult
from backend.models.task import TaskStatus
from backend.models.transcript import TranscriptResult
from backend.services.prompt_manager import PromptManager
from backend.services.whisper_client import WhisperClient

TASK_RESULTS_DIR = "task_results"


class PipelineService:
    """视频事实核查 Pipeline: 下载 → 字幕/转写 → 核查"""

    def __init__(self, on_status_change: Callable[[TaskStatus, str], None] | None = None):
        settings = get_settings()
        self.output_dir = TASK_RESULTS_DIR
        os.makedirs(self.output_dir, exist_ok=True)
        self.whisper_client = WhisperClient(settings.WHISPER_SERVICE_URL)
        self.prompt_mgr = PromptManager()
        self._on_status_change = on_status_change

    async def run(self, task_id: str, video_url: str, platform: str):
        task_dir = os.path.join(self.output_dir, task_id)
        os.makedirs(task_dir, exist_ok=True)

        try:
            # 1. 下载音频
            self._update_status(task_id, TaskStatus.DOWNLOADING)
            downloader = get_downloader(platform)
            audio = await asyncio.to_thread(
                downloader.download_audio, video_url, task_dir
            )

            # 2. 获取文本 (优先平台字幕，fallback 到 Whisper)
            self._update_status(task_id, TaskStatus.TRANSCRIBING)
            transcript = await self._get_transcript(downloader, video_url, task_dir, audio)

            # 3. 事实核查
            self._update_status(task_id, TaskStatus.FACT_CHECKING)
            from backend.main import llm_service
            if not llm_service:
                raise RuntimeError("LLM Service not initialized. Please configure it in Settings.")
            prompt = self._build_fact_check_prompt(transcript, audio)
            fact_check_result = await llm_service.get_response(prompt)

            # 4. 保存结果
            self._save_result(task_id, audio, transcript, fact_check_result)
            self._update_status(task_id, TaskStatus.SUCCESS)

            # 5. 保存历史记录
            try:
                from backend.routers.history import history_manager
                history_manager.add({
                    "type": "video",
                    "input": video_url,
                    "prompt_template": self.prompt_mgr.get_prompt(),
                    "status": "success",
                    "video_title": audio.title,
                    "platform": audio.platform,
                    "video_id": audio.video_id,
                    "duration": audio.duration,
                    "cover_url": audio.cover_url,
                    "description": audio.description,
                    "transcript_language": transcript.language,
                    "transcript": transcript.full_text,
                    "fact_check": fact_check_result,
                })
            except Exception:
                pass

        except Exception as e:
            self._update_status(task_id, TaskStatus.FAILED, str(e))
            try:
                from backend.routers.history import history_manager
                history_manager.add({
                    "type": "video",
                    "input": video_url,
                    "prompt_template": self.prompt_mgr.get_prompt(),
                    "status": "failed",
                    "error": str(e),
                })
            except Exception:
                pass

    async def _get_transcript(
        self,
        downloader,
        video_url: str,
        output_dir: str,
        audio: AudioDownloadResult,
    ) -> TranscriptResult:
        """优先平台字幕 → fallback Whisper"""
        subtitles = await asyncio.to_thread(
            downloader.download_subtitles, video_url, output_dir
        )
        if subtitles and subtitles.segments:
            return subtitles
        return await self.whisper_client.transcribe(audio.file_path)

    def _build_fact_check_prompt(self, transcript: TranscriptResult, audio: AudioDownloadResult) -> str:
        template = self.prompt_mgr.get_prompt()
        context = (
            f"视频标题: {audio.title}\n"
            f"视频平台: {audio.platform}\n\n"
            f"转写文本:\n{transcript.full_text}"
        )
        if "{query}" in template:
            return template.format(query=context)
        return f"{template}\n\n{context}"

    def _update_status(self, task_id: str, status: TaskStatus, message: str = ""):
        status_file = os.path.join(self.output_dir, task_id, "status.json")
        data = {"task_id": task_id, "status": status.value}
        if message:
            data["message"] = message
        # Merge with existing data if present
        if os.path.exists(status_file):
            try:
                with open(status_file) as f:
                    existing = json.load(f)
                existing.update(data)
                data = existing
            except Exception:
                pass
        with open(status_file, "w") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

        if self._on_status_change:
            try:
                self._on_status_change(status, message)
            except Exception:
                pass

    def _save_result(
        self,
        task_id: str,
        audio: AudioDownloadResult,
        transcript: TranscriptResult,
        fact_check: str,
    ):
        status_file = os.path.join(self.output_dir, task_id, "status.json")
        data = {
            "task_id": task_id,
            "status": TaskStatus.SUCCESS.value,
            "result": {
                "video_title": audio.title,
                "platform": audio.platform,
                "video_id": audio.video_id,
                "duration": audio.duration,
                "cover_url": audio.cover_url,
                "description": audio.description,
                "transcript_language": transcript.language,
                "transcript": transcript.full_text,
                "fact_check": fact_check,
            },
        }
        with open(status_file, "w") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def get_status(self, task_id: str) -> dict | None:
        status_file = os.path.join(self.output_dir, task_id, "status.json")
        if not os.path.exists(status_file):
            return None
        with open(status_file) as f:
            return json.load(f)
