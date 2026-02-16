"""Core message handling logic for Feishu bot integration."""

import asyncio
import logging
import os
import re
import uuid
from collections import OrderedDict
from urllib.parse import urlparse

from backend.models.task import TaskStatus
from backend.services.feishu_card import (
    build_continuation_cards,
    build_processing_card,
    build_progress_card,
    build_text_continuation_cards,
    build_text_result_card,
)
from backend.services.feishu_client import FeishuClient
from backend.services.pipeline import PipelineService
from backend.services.prompt_manager import PromptManager
from backend.services.llm import build_multimodal_contents
from backend.utils.url_parser import detect_platform

logger = logging.getLogger(__name__)

# Domains that indicate a video URL (mirrors url_parser.py platform list)
_VIDEO_DOMAINS = {
    "bilibili.com", "b23.tv",
    "youtube.com", "youtu.be",
    "douyin.com",
    "tiktok.com",
    "kuaishou.com", "gifshow.com",
}

_MAX_DEDUP = 1024


class FeishuMessageHandler:
    """Handles incoming Feishu messages, dispatching to text or video pipelines."""

    def __init__(self, client: FeishuClient):
        self.client = client
        self.prompt_mgr = PromptManager()
        self._seen_events: OrderedDict[str, None] = OrderedDict()

    async def handle_message(self, chat_id: str, text: str, event_id: str, message_id: str | None = None):
        """Entry point called from the event callback.

        Args:
            chat_id: Feishu chat ID (for sending messages).
            text: Cleaned message text.
            event_id: Feishu event ID for dedup.
            message_id: Original message ID (for reply in group chat).
        """
        # Dedup
        if event_id in self._seen_events:
            logger.debug("Duplicate event %s, skipping", event_id)
            return
        self._seen_events[event_id] = None
        if len(self._seen_events) > _MAX_DEDUP:
            self._seen_events.popitem(last=False)

        text = self._clean_message(text)
        if not text.strip():
            return

        video_url = self._extract_video_url(text)
        if video_url:
            await self._handle_video(chat_id, video_url)
        else:
            await self._handle_text(chat_id, text)

    async def handle_image_message(self, chat_id: str, image_key: str, message_id: str, event_id: str):
        """Handle an image message for fact-checking."""
        # Dedup
        if event_id in self._seen_events:
            logger.debug("Duplicate event %s, skipping", event_id)
            return
        self._seen_events[event_id] = None
        if len(self._seen_events) > _MAX_DEDUP:
            self._seen_events.popitem(last=False)

        query_label = "[图片消息]"

        # Send processing card
        card = build_processing_card(query_label)
        card_msg_id = self.client.send_card(chat_id, card)

        try:
            from backend.main import llm_service
            if not llm_service:
                raise RuntimeError("LLM Service not initialized")

            # Download image
            image_data = self.client.download_image(message_id, image_key)
            if not image_data:
                raise RuntimeError("Failed to download image from Feishu")

            # Save image to disk
            upload_dir = "uploads/images"
            os.makedirs(upload_dir, exist_ok=True)
            image_filename = f"{uuid.uuid4()}.jpg"
            image_path = os.path.join(upload_dir, image_filename)
            with open(image_path, "wb") as f:
                f.write(image_data)

            # Build multimodal contents
            prompt_text = self.prompt_mgr.get_prompt()
            contents = build_multimodal_contents(prompt_text, [image_data])

            result = await llm_service.get_response(contents)

            # Update card with result
            result_card = build_text_result_card(query_label, result, success=True)
            if card_msg_id:
                self.client.update_card(card_msg_id, result_card)
            else:
                card_msg_id = self.client.send_card(chat_id, result_card)

            # Send continuation cards for overflow content
            for cont_card in build_text_continuation_cards(result):
                if card_msg_id:
                    card_msg_id = self.client.reply_card(card_msg_id, cont_card)
                else:
                    card_msg_id = self.client.send_card(chat_id, cont_card)

            self._save_history(query_label, "success", result=result, images=[image_path])

        except Exception as e:
            logger.exception("Image fact-check failed")
            error_card = build_text_result_card(query_label, str(e), success=False)
            if card_msg_id:
                self.client.update_card(card_msg_id, error_card)
            else:
                self.client.send_card(chat_id, error_card)
            self._save_history(query_label, "failed", error=str(e), images=[image_path] if 'image_path' in locals() else [])

    def _extract_video_url(self, text: str) -> str | None:
        """Extract the first video platform URL from text, if any."""
        url_pattern = re.compile(r'https?://[^\s<>\"\']+')
        for match in url_pattern.finditer(text):
            url = match.group(0)
            try:
                host = urlparse(url).hostname or ""
                for domain in _VIDEO_DOMAINS:
                    if host.endswith(domain):
                        return url
            except Exception:
                continue
        return None

    def _clean_message(self, text: str) -> str:
        """Remove @mention tags from group chat messages."""
        # Feishu @mention format: @_user_1  or @_all
        cleaned = re.sub(r'@_\w+\s*', '', text)
        return cleaned.strip()

    async def _handle_text(self, chat_id: str, query: str):
        """Handle plain-text fact-check query."""
        # Send "processing" card
        card = build_processing_card(query)
        msg_id = self.client.send_card(chat_id, card)

        try:
            from backend.main import llm_service
            if not llm_service:
                raise RuntimeError("LLM Service not initialized")

            formatted_prompt = self.prompt_mgr.format_prompt(query)
            result = await llm_service.get_response(formatted_prompt)

            # Update card with result
            result_card = build_text_result_card(query, result, success=True)
            if msg_id:
                self.client.update_card(msg_id, result_card)
            else:
                msg_id = self.client.send_card(chat_id, result_card)

            # Send continuation cards for overflow content
            for cont_card in build_text_continuation_cards(result):
                if msg_id:
                    msg_id = self.client.reply_card(msg_id, cont_card)
                else:
                    msg_id = self.client.send_card(chat_id, cont_card)

            # Save history
            self._save_history(query, "success", result=result)

        except Exception as e:
            logger.exception("Text fact-check failed")
            error_card = build_text_result_card(query, str(e), success=False)
            if msg_id:
                self.client.update_card(msg_id, error_card)
            else:
                self.client.send_card(chat_id, error_card)

            self._save_history(query, "failed", error=str(e))

    async def _handle_video(self, chat_id: str, video_url: str):
        """Handle video fact-check by launching the pipeline with progress callbacks."""
        # Detect platform
        try:
            platform = detect_platform(video_url)
        except ValueError as e:
            error_card = build_progress_card(TaskStatus.FAILED, video_url, message=str(e))
            self.client.send_card(chat_id, error_card)
            return

        # Send initial progress card
        card = build_progress_card(TaskStatus.DOWNLOADING, video_url)
        msg_id = self.client.send_card(chat_id, card)

        # Store result for the final callback
        final_result: dict = {}

        def on_status_change(status: TaskStatus, message: str = ""):
            """Sync callback invoked by PipelineService._update_status."""
            nonlocal final_result
            if status == TaskStatus.SUCCESS:
                # Read the result from task files
                result_text = final_result.get("fact_check", "")
                updated_card = build_progress_card(status, video_url, result=result_text)
            elif status == TaskStatus.FAILED:
                updated_card = build_progress_card(status, video_url, message=message)
            else:
                updated_card = build_progress_card(status, video_url)

            if msg_id:
                self.client.update_card(msg_id, updated_card)

        task_id = str(uuid.uuid4())

        # We need to capture the fact_check result before SUCCESS callback.
        # Patch: wrap the pipeline run to capture the result.
        pipeline = PipelineService(on_status_change=on_status_change)

        async def _run_pipeline():
            """Run pipeline and capture result for the success card."""
            task_dir = f"{pipeline.output_dir}/{task_id}"
            try:
                await pipeline.run(task_id, video_url, platform)
                # After success, read the result and update the card
                import json, os
                status_file = os.path.join(task_dir, "status.json")
                if os.path.exists(status_file):
                    with open(status_file) as f:
                        data = json.load(f)
                    result_text = data.get("result", {}).get("fact_check", "")
                    if result_text and msg_id:
                        success_card = build_progress_card(
                            TaskStatus.SUCCESS, video_url, result=result_text
                        )
                        self.client.update_card(msg_id, success_card)
                        # Send continuation cards for overflow
                        last_id = msg_id
                        for cont_card in build_continuation_cards(result_text):
                            reply_id = self.client.reply_card(last_id, cont_card)
                            if reply_id:
                                last_id = reply_id
            except Exception:
                logger.exception("Video pipeline failed for %s", video_url)

        asyncio.create_task(_run_pipeline())

    def _save_history(self, query: str, status: str, result: str = "", error: str = "", images: list[str] | None = None):
        try:
            from backend.routers.history import history_manager
            record: dict = {
                "type": "text",
                "source": "feishu",
                "input": query,
                "prompt_template": self.prompt_mgr.get_prompt(),
                "status": status,
            }
            if result:
                record["result"] = result
            if error:
                record["error"] = error
            if images:
                record["images"] = images
            history_manager.add(record)
        except Exception:
            logger.exception("Failed to save history")
