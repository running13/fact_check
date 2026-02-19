import json
import os
import threading
import uuid
from datetime import datetime, timezone

HISTORY_FILE = "history.json"
MAX_RECORDS = 200


class HistoryManager:
    def __init__(self, history_file: str = HISTORY_FILE):
        self.history_file = history_file
        self._lock = threading.Lock()

    def _load(self) -> list[dict]:
        if not os.path.exists(self.history_file):
            return []
        try:
            with open(self.history_file) as f:
                data = json.load(f)
            if isinstance(data, list):
                return data
        except (json.JSONDecodeError, OSError):
            pass
        return []

    def _save(self, records: list[dict]):
        with open(self.history_file, "w") as f:
            json.dump(records, f, ensure_ascii=False, indent=2)

    def add(self, record: dict) -> dict:
        record["id"] = str(uuid.uuid4())
        record["timestamp"] = datetime.now(timezone.utc).isoformat()
        with self._lock:
            records = self._load()
            records.insert(0, record)
            if len(records) > MAX_RECORDS:
                records = records[:MAX_RECORDS]
            self._save(records)
        self._sync_to_notion(record)
        return record

    def _sync_to_notion(self, record: dict):
        """Fire-and-forget Notion sync."""
        try:
            from backend.services.notion_config import NotionConfigManager
            cfg = NotionConfigManager().get()
            if not cfg.get("enabled") or not cfg.get("token") or not cfg.get("page_id"):
                return
            if record.get("status") != "success":
                return
            import asyncio
            from backend.services.notion_client import NotionService
            service = NotionService(cfg["token"], cfg["page_id"])

            async def _do_sync():
                url = await service.create_page(record)
                if url and record.get("id"):
                    self.update(record["id"], {"notion_url": url})

            try:
                loop = asyncio.get_running_loop()
                loop.create_task(_do_sync())
            except RuntimeError:
                threading.Thread(
                    target=lambda: asyncio.run(_do_sync()),
                    daemon=True,
                ).start()
        except Exception:
            pass

    def list_all(self) -> list[dict]:
        with self._lock:
            return self._load()

    def get(self, record_id: str) -> dict | None:
        with self._lock:
            for r in self._load():
                if r.get("id") == record_id:
                    return r
        return None

    def delete(self, record_id: str) -> bool:
        with self._lock:
            records = self._load()
            new_records = [r for r in records if r.get("id") != record_id]
            if len(new_records) == len(records):
                return False
            self._save(new_records)
            return True

    def update(self, record_id: str, fields: dict) -> dict | None:
        """Update specific fields on a record. Returns updated record or None."""
        with self._lock:
            records = self._load()
            for r in records:
                if r.get("id") == record_id:
                    r.update(fields)
                    self._save(records)
                    return r
        return None

    def clear(self):
        with self._lock:
            self._save([])
