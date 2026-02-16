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
        return record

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

    def clear(self):
        with self._lock:
            self._save([])
