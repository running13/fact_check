import json
import os

NOTION_CONFIG_FILE = "notion_config.json"


class NotionConfigManager:
    def __init__(self, config_file: str = NOTION_CONFIG_FILE):
        self.config_file = config_file

    def get(self) -> dict:
        """Return Notion config."""
        saved = self._read_file()
        if saved:
            return saved
        return {"enabled": False, "token": "", "page_id": ""}

    def get_masked(self) -> dict:
        """Return config with token masked for frontend display."""
        cfg = self.get()
        token = cfg.get("token", "")
        has_token = bool(token)
        return {
            "enabled": cfg.get("enabled", False),
            "has_token": has_token,
            "page_id": cfg.get("page_id", ""),
        }

    def save(self, token: str | None, page_id: str, enabled: bool) -> dict:
        """Save config. If token is None, keep the existing one."""
        current = self.get()
        data = {
            "enabled": enabled,
            "token": token if token is not None else current.get("token", ""),
            "page_id": page_id,
        }
        with open(self.config_file, "w") as f:
            json.dump(data, f, indent=2)
        return data

    def _read_file(self) -> dict | None:
        if not os.path.exists(self.config_file):
            return None
        try:
            with open(self.config_file) as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return None
