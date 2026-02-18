
import json
import os

PROMPT_FILE = "prompt_config.json"
DEFAULT_PROMPT = "Fact check this: {query}"
_SUMMARY_PROMPT_FILE = os.path.join(os.path.dirname(__file__), "..", "..", "reference", "总结提示词.txt")


def _load_default_summary_prompt() -> str:
    try:
        with open(_SUMMARY_PROMPT_FILE, "r") as f:
            return f.read().strip() + "\n\n---\n以下是带时间戳的视频转写文本:\n{query}"
    except FileNotFoundError:
        return "请总结以下视频转写文本的核心观点:\n{query}"


DEFAULT_SUMMARY_PROMPT = _load_default_summary_prompt()

class PromptManager:
    def __init__(self, prompt_file=PROMPT_FILE):
        self.prompt_file = prompt_file
        self.ensure_file_exists()

    def ensure_file_exists(self):
        if not os.path.exists(self.prompt_file):
            self.save_prompt(DEFAULT_PROMPT)

    def _read_config(self) -> dict:
        try:
            with open(self.prompt_file, "r") as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return {}

    def _write_config(self, data: dict):
        with open(self.prompt_file, "w") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

    def get_prompt(self):
        return self._read_config().get("template", DEFAULT_PROMPT)

    def save_prompt(self, template: str):
        data = self._read_config()
        data["template"] = template
        self._write_config(data)

    def format_prompt(self, query: str) -> str:
        template = self.get_prompt()
        if "{query}" in template:
            return template.format(query=query)
        else:
            # Fallback: append query if placeholder is missing
            return f"{template}\n\nQuery: {query}"

    def get_summary_prompt(self) -> str:
        return self._read_config().get("summary_template", DEFAULT_SUMMARY_PROMPT)

    def save_summary_prompt(self, template: str):
        data = self._read_config()
        data["summary_template"] = template
        self._write_config(data)

    def format_summary_prompt(self, query: str) -> str:
        template = self.get_summary_prompt()
        if "{query}" in template:
            return template.format(query=query)
        else:
            return f"{template}\n\n{query}"
