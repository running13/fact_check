from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    GOOGLE_API_KEY: str = "your_google_api_key_here"
    MODEL_NAME: str = "gemini-pro"
    BASE_URL: str | None = None
    OPENAI_API_KEY: str = ""
    OPENAI_BASE_URL: str = ""
    WHISPER_SERVICE_URL: str = "http://localhost:8001"
    BILIBILI_COOKIES_FILE: str = ""
    DOUYIN_COOKIES: str = ""
    VIDEO_API_URL: str = ""
    VIDEO_API_CLIENT_ID: str = ""
    VIDEO_API_SECRET_KEY: str = ""

    # Feishu bot (optional)
    FEISHU_APP_ID: str = ""
    FEISHU_APP_SECRET: str = ""
    FEISHU_VERIFICATION_TOKEN: str = ""
    FEISHU_ENCRYPT_KEY: str = ""

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


@lru_cache()
def get_settings():
    return Settings()
