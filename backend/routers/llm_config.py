from fastapi import APIRouter
from pydantic import BaseModel

from backend.services.llm_config import LLMConfigManager

router = APIRouter()

config_manager = LLMConfigManager()


class LLMConfigUpdate(BaseModel):
    api_key: str | None = None  # None means keep existing
    model_name: str = ""
    base_url: str = ""
    fallback_model_name: str = ""
    provider: str = "gemini"
    whisper_service_url: str = ""


@router.get("/llm-config")
async def get_llm_config():
    return config_manager.get_masked()


@router.post("/llm-config")
async def save_llm_config(update: LLMConfigUpdate):
    # If api_key is empty string, treat as "keep existing"
    api_key = update.api_key if update.api_key else None
    config_manager.save(
        api_key, update.model_name, update.base_url,
        update.fallback_model_name, update.provider,
        update.whisper_service_url,
    )

    # Reinitialize global LLM service
    from backend.main import reinit_llm
    reinit_llm()

    return {
        "message": "LLM config saved and service reinitialized",
        **config_manager.get_masked(),
    }
