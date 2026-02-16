
import json
import os

PROMPT_FILE = "prompt_config.json"
DEFAULT_PROMPT = "Fact check this: {query}"

class PromptManager:
    def __init__(self, prompt_file=PROMPT_FILE):
        self.prompt_file = prompt_file
        self.ensure_file_exists()

    def ensure_file_exists(self):
        if not os.path.exists(self.prompt_file):
            self.save_prompt(DEFAULT_PROMPT)

    def get_prompt(self):
        try:
            with open(self.prompt_file, "r") as f:
                data = json.load(f)
                return data.get("template", DEFAULT_PROMPT)
        except (FileNotFoundError, json.JSONDecodeError):
            return DEFAULT_PROMPT

    def save_prompt(self, template: str):
        with open(self.prompt_file, "w") as f:
            json.dump({"template": template}, f, indent=2)

    def format_prompt(self, query: str) -> str:
        template = self.get_prompt()
        if "{query}" in template:
            return template.format(query=query)
        else:
            # Fallback: append query if placeholder is missing
            return f"{template}\n\nQuery: {query}"
