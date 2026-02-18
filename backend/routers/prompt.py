from fastapi import APIRouter
from pydantic import BaseModel

from backend.services.prompt_manager import PromptManager

router = APIRouter()


class PromptUpdate(BaseModel):
    template: str | None = None
    summary_template: str | None = None


def get_prompt_manager() -> PromptManager:
    from backend.main import prompt_manager
    return prompt_manager


@router.get("/prompt")
async def get_prompt():
    pm = get_prompt_manager()
    return {
        "template": pm.get_prompt(),
        "summary_template": pm.get_summary_prompt(),
    }


@router.post("/prompt")
async def update_prompt(update: PromptUpdate):
    pm = get_prompt_manager()
    if update.template is not None:
        pm.save_prompt(update.template)
    if update.summary_template is not None:
        pm.save_summary_prompt(update.summary_template)
    return {
        "message": "Prompt updated successfully",
        "template": pm.get_prompt(),
        "summary_template": pm.get_summary_prompt(),
    }
