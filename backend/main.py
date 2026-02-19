from contextlib import asynccontextmanager
import os

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from backend.services.llm import GeminiService, LLMService, OpenAIService, RetryLLMService
from backend.services.llm_config import LLMConfigManager
from backend.services.prompt_manager import PromptManager
from backend.routers import check, prompt, pipeline, health, cookies, llm_config, history, feishu, notion

# Global service instances
llm_service: LLMService | None = None
prompt_manager = PromptManager()
llm_config_manager = LLMConfigManager()


def reinit_llm():
    """Reinitialize the LLM service from saved config."""
    global llm_service
    cfg = llm_config_manager.get()
    provider = cfg.get("provider", "gemini")
    api_key = cfg.get("api_key", "")
    model_name = cfg.get("model_name", "")
    base_url = cfg.get("base_url", "") or None
    fallback_model = cfg.get("fallback_model_name", "")
    if api_key and model_name:
        if provider == "openai":
            primary = OpenAIService(api_key, model_name, base_url)
            fallback = OpenAIService(api_key, fallback_model, base_url) if fallback_model else None
        else:
            primary = GeminiService(api_key, model_name, base_url)
            fallback = GeminiService(api_key, fallback_model, base_url) if fallback_model else None
        llm_service = RetryLLMService(primary, fallback)
        fallback_info = f" (fallback: {fallback_model})" if fallback_model else ""
        print(f"Initialized LLM service with {provider} model {model_name}{fallback_info}")
    else:
        llm_service = None
        print("LLM config incomplete. LLM features disabled.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    os.makedirs("uploads/images", exist_ok=True)
    reinit_llm()
    feishu.init_feishu()
    yield


app = FastAPI(title="Fact Check API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(check.router, prefix="/api")
app.include_router(prompt.router, prefix="/api")
app.include_router(pipeline.router, prefix="/api")
app.include_router(health.router, prefix="/api")
app.include_router(cookies.router, prefix="/api")
app.include_router(llm_config.router, prefix="/api")
app.include_router(history.router, prefix="/api")
app.include_router(feishu.router, prefix="/api")
app.include_router(notion.router, prefix="/api")

os.makedirs("uploads", exist_ok=True)
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")
app.mount("/", StaticFiles(directory="frontend", html=True), name="static")

if __name__ == "__main__":
    uvicorn.run("backend.main:app", host="0.0.0.0", port=8000, reload=True)
