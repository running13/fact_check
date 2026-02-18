import json
import os

from backend.config import get_settings

LLM_CONFIG_FILE = "llm_config.json"


class LLMConfigManager:
    def __init__(self, config_file: str = LLM_CONFIG_FILE):
        self.config_file = config_file

    def get(self) -> dict:
        """Return LLM config. Saved config takes priority, then env vars."""
        saved = self._read_file()
        if saved and saved.get("api_key"):
            return saved
        # Fallback to env vars
        settings = get_settings()
        return {
            "provider": "gemini",
            "api_key": settings.GOOGLE_API_KEY,
            "model_name": settings.MODEL_NAME,
            "base_url": settings.BASE_URL or "",
            "fallback_model_name": "",
        }

    def get_masked(self) -> dict:
        """Return config with api_key masked for frontend display."""
        cfg = self.get()
        api_key = cfg.get("api_key", "")
        if api_key and api_key != "your_google_api_key_here":
            masked = "*" * max(0, len(api_key) - 4) + api_key[-4:]
        else:
            masked = ""
        return {
            "provider": cfg.get("provider", "gemini"),
            "api_key_masked": masked,
            "has_api_key": bool(api_key and api_key != "your_google_api_key_here"),
            "model_name": cfg.get("model_name", ""),
            "base_url": cfg.get("base_url", ""),
            "fallback_model_name": cfg.get("fallback_model_name", ""),
        }

    def save(self, api_key: str | None, model_name: str, base_url: str,
             fallback_model_name: str = "", provider: str = "gemini"):
        """Save config. If api_key is None, keep the existing one."""
        current = self.get()
        data = {
            "provider": provider,
            "api_key": api_key if api_key is not None else current.get("api_key", ""),
            "model_name": model_name,
            "base_url": base_url,
            "fallback_model_name": fallback_model_name,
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
