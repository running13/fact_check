from fastapi import APIRouter
from pydantic import BaseModel

from backend.services.notion_config import NotionConfigManager
from backend.services.notion_client import NotionService
from backend.services.history_manager import HistoryManager

router = APIRouter()

config_manager = NotionConfigManager()
history_manager = HistoryManager()


class NotionConfigUpdate(BaseModel):
    token: str | None = None  # None means keep existing
    page_id: str = ""
    enabled: bool = False


@router.get("/notion-config")
async def get_notion_config():
    return config_manager.get_masked()


@router.post("/notion-config")
async def save_notion_config(update: NotionConfigUpdate):
    token = update.token if update.token else None
    config_manager.save(token, update.page_id, update.enabled)
    return {"message": "Notion config saved", **config_manager.get_masked()}


@router.post("/notion/test")
async def test_notion_connection():
    cfg = config_manager.get()
    token = cfg.get("token", "")
    page_id = cfg.get("page_id", "")
    if not token or not page_id:
        return {"ok": False, "error": "Token and Page ID are required"}
    service = NotionService(token, page_id)
    return await service.test_connection()


@router.post("/notion/sync/{record_id}")
async def sync_to_notion(record_id: str, force: bool = False):
    cfg = config_manager.get()
    token = cfg.get("token", "")
    page_id = cfg.get("page_id", "")
    if not token or not page_id:
        return {"ok": False, "error": "Notion not configured"}

    record = history_manager.get(record_id)
    if record is None:
        return {"ok": False, "error": "Record not found"}

    # Dedup: skip if already synced (unless force=True)
    if not force and record.get("notion_url"):
        return {"ok": True, "url": record["notion_url"], "already_synced": True}

    service = NotionService(token, page_id)
    url = await service.create_page(record)
    if url:
        history_manager.update(record_id, {"notion_url": url})
        return {"ok": True, "url": url}
    return {"ok": False, "error": "Failed to create Notion page"}
