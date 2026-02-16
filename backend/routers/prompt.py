from fastapi import APIRouter
from pydantic import BaseModel

from backend.services.prompt_manager import PromptManager

router = APIRouter()


class PromptUpdate(BaseModel):
    template: str


def get_prompt_manager() -> PromptManager:
    from backend.main import prompt_manager
    return prompt_manager


@router.get("/prompt")
async def get_prompt():
    pm = get_prompt_manager()
    return {"template": pm.get_prompt()}


@router.post("/prompt")
async def update_prompt(update: PromptUpdate):
    pm = get_prompt_manager()
    pm.save_prompt(update.template)
    return {"message": "Prompt updated successfully", "template": update.template}
