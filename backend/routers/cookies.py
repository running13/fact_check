from fastapi import APIRouter
from pydantic import BaseModel

from backend.services.cookie_manager import CookieManager, COOKIE_PLATFORMS

router = APIRouter()

cookie_manager = CookieManager()


class CookiesUpdate(BaseModel):
    cookies: dict[str, str]


@router.get("/cookies")
async def get_cookies():
    return {
        "cookies": cookie_manager.get_all(),
        "platforms": COOKIE_PLATFORMS,
    }


@router.post("/cookies")
async def save_cookies(update: CookiesUpdate):
    cookie_manager.save_all(update.cookies)
    return {"message": "Cookies saved successfully"}
