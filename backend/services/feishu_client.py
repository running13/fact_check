"""Feishu (Lark) API client wrapping lark-oapi SDK."""

import json
import logging

import lark_oapi as lark
from lark_oapi.api.im.v1 import (
    CreateMessageRequest,
    CreateMessageRequestBody,
    GetMessageResourceRequest,
    PatchMessageRequest,
    PatchMessageRequestBody,
    ReplyMessageRequest,
    ReplyMessageRequestBody,
)

logger = logging.getLogger(__name__)


class FeishuClient:
    """Thin wrapper around lark.Client for message card operations."""

    def __init__(self, app_id: str, app_secret: str):
        self.client = lark.Client.builder() \
            .app_id(app_id) \
            .app_secret(app_secret) \
            .log_level(lark.LogLevel.WARNING) \
            .build()

    def send_card(self, chat_id: str, card_content: dict) -> str | None:
        """Send an interactive card message. Returns message_id on success."""
        body = CreateMessageRequestBody.builder() \
            .msg_type("interactive") \
            .receive_id(chat_id) \
            .content(json.dumps(card_content, ensure_ascii=False)) \
            .build()
        req = CreateMessageRequest.builder() \
            .receive_id_type("chat_id") \
            .request_body(body) \
            .build()

        resp = self.client.im.v1.message.create(req)
        if not resp.success():
            logger.error("send_card failed: code=%s msg=%s", resp.code, resp.msg)
            return None
        return resp.data.message_id

    def update_card(self, message_id: str, card_content: dict) -> bool:
        """Update an existing card message in-place."""
        body = PatchMessageRequestBody.builder() \
            .content(json.dumps(card_content, ensure_ascii=False)) \
            .build()
        req = PatchMessageRequest.builder() \
            .message_id(message_id) \
            .request_body(body) \
            .build()

        resp = self.client.im.v1.message.patch(req)
        if not resp.success():
            logger.error("update_card failed: code=%s msg=%s", resp.code, resp.msg)
            return False
        return True

    def reply_card(self, message_id: str, card_content: dict) -> str | None:
        """Reply to a message with a card. Returns new message_id on success."""
        body = ReplyMessageRequestBody.builder() \
            .msg_type("interactive") \
            .content(json.dumps(card_content, ensure_ascii=False)) \
            .build()
        req = ReplyMessageRequest.builder() \
            .message_id(message_id) \
            .request_body(body) \
            .build()

        resp = self.client.im.v1.message.reply(req)
        if not resp.success():
            logger.error("reply_card failed: code=%s msg=%s", resp.code, resp.msg)
            return None
        return resp.data.message_id

    def download_image(self, message_id: str, image_key: str) -> bytes | None:
        """Download an image resource from a Feishu message. Returns raw bytes."""
        req = GetMessageResourceRequest.builder() \
            .message_id(message_id) \
            .file_key(image_key) \
            .type("image") \
            .build()

        resp = self.client.im.v1.message_resource.get(req)
        if not resp.success():
            logger.error("download_image failed: code=%s msg=%s", resp.code, resp.msg)
            return None
        return resp.file.read()
