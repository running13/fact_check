import json
import os

COOKIES_FILE = "cookies_config.json"

# Platforms that support cookies
COOKIE_PLATFORMS = {
    "bilibili": "Bilibili",
    "youtube": "YouTube",
    "douyin": "Douyin",
    "kuaishou": "Kuaishou",
}


class CookieManager:
    def __init__(self, cookies_file: str = COOKIES_FILE):
        self.cookies_file = cookies_file
        self._ensure_file()

    def _ensure_file(self):
        if not os.path.exists(self.cookies_file):
            self._save({})

    def _save(self, data: dict):
        with open(self.cookies_file, "w") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

    def get_all(self) -> dict[str, str]:
        """Return cookies for all platforms. Missing platforms return empty string."""
        try:
            with open(self.cookies_file) as f:
                data = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            data = {}
        return {p: data.get(p, "") for p in COOKIE_PLATFORMS}

    def get(self, platform: str) -> str:
        """Return cookie string for a single platform."""
        return self.get_all().get(platform, "")

    def save_all(self, cookies: dict[str, str]):
        """Save cookies for multiple platforms at once."""
        current = self.get_all()
        for platform, value in cookies.items():
            if platform in COOKIE_PLATFORMS:
                current[platform] = value
        self._save(current)
