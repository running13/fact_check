"""Feishu long-connection (WebSocket) client setup.

Uses lark-oapi's built-in WsClient for persistent event subscription,
eliminating the need for a public webhook URL.
"""

import asyncio
import json
import logging
import threading

from fastapi import APIRouter

from lark_oapi.api.im.v1 import P2ImMessageReceiveV1
from lark_oapi.event.dispatcher_handler import EventDispatcherHandler
from lark_oapi.ws.client import Client as WsClient

from backend.config import get_settings
from backend.services.feishu_client import FeishuClient
from backend.services.feishu_handler import FeishuMessageHandler

logger = logging.getLogger(__name__)

router = APIRouter()

# Module-level state, initialised in init_feishu()
_ws_client: WsClient | None = None
_msg_handler: FeishuMessageHandler | None = None
# Reference to FastAPI's event loop for bridging sync callback → async
_main_loop: asyncio.AbstractEventLoop | None = None


def init_feishu():
    """Initialise Feishu WsClient and start it in a background thread.

    Called during FastAPI lifespan startup. Silently skips if Feishu env vars
    are not configured, so the rest of the app works normally.
    """
    global _ws_client, _msg_handler, _main_loop

    settings = get_settings()
    if not settings.FEISHU_APP_ID or not settings.FEISHU_APP_SECRET:
        logger.info("Feishu not configured (FEISHU_APP_ID / FEISHU_APP_SECRET empty), skipping init")
        return

    _main_loop = asyncio.get_running_loop()

    client = FeishuClient(settings.FEISHU_APP_ID, settings.FEISHU_APP_SECRET)
    _msg_handler = FeishuMessageHandler(client)

    def _on_message(event: P2ImMessageReceiveV1) -> None:
        """Sync callback invoked by lark-oapi on the WS thread.

        Schedules the async handler on FastAPI's main event loop.
        """
        try:
            msg = event.event.message
            chat_id = msg.chat_id
            message_id = msg.message_id
            event_id = event.header.event_id

            msg_type = msg.message_type
            if msg_type == "image":
                content = json.loads(msg.content)
                image_key = content.get("image_key", "")
                if not image_key:
                    return
                asyncio.run_coroutine_threadsafe(
                    _msg_handler.handle_image_message(chat_id, image_key, message_id, event_id),
                    _main_loop,
                )
                return

            if msg_type != "text":
                logger.debug("Ignoring non-text message type: %s", msg_type)
                return

            content = json.loads(msg.content)
            text = content.get("text", "")
            if not text:
                return

            # Bridge WS thread → main asyncio loop
            asyncio.run_coroutine_threadsafe(
                _msg_handler.handle_message(chat_id, text, event_id, message_id),
                _main_loop,
            )
        except Exception:
            logger.exception("Error in Feishu message callback")

    event_handler = EventDispatcherHandler.builder(
        settings.FEISHU_ENCRYPT_KEY,
        settings.FEISHU_VERIFICATION_TOKEN,
    ).register_p2_im_message_receive_v1(_on_message).build()

    _ws_client = WsClient(
        app_id=settings.FEISHU_APP_ID,
        app_secret=settings.FEISHU_APP_SECRET,
        event_handler=event_handler,
        auto_reconnect=True,
    )

    def _run_ws():
        """Run WsClient in a dedicated event loop on this thread.

        lark-oapi stores a module-level ``loop`` captured at import time,
        which in uvicorn is the already-running uvloop.  Calling
        ``loop.run_until_complete()`` from a thread on that loop raises
        "this event loop is already running".  Fix: create a fresh loop
        for this thread and patch the module-level reference.
        """
        import lark_oapi.ws.client as _ws_mod

        new_loop = asyncio.new_event_loop()
        asyncio.set_event_loop(new_loop)
        _ws_mod.loop = new_loop
        _ws_client.start()

    thread = threading.Thread(target=_run_ws, daemon=True)
    thread.start()

    logger.info("Feishu bot started (WebSocket long-connection)")
