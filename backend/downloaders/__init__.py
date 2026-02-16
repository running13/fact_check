from backend.downloaders.bilibili import BilibiliDownloader
from backend.downloaders.youtube import YoutubeDownloader
from backend.downloaders.douyin import DouyinDownloader
from backend.downloaders.kuaishou import KuaishouDownloader
from backend.downloaders.base import Downloader

PLATFORM_MAP: dict[str, type[Downloader]] = {
    "bilibili": BilibiliDownloader,
    "youtube": YoutubeDownloader,
    "douyin": DouyinDownloader,
    "tiktok": DouyinDownloader,
    "kuaishou": KuaishouDownloader,
}


def get_downloader(platform: str) -> Downloader:
    from backend.services.cookie_manager import CookieManager

    cls = PLATFORM_MAP.get(platform)
    if not cls:
        raise ValueError(f"不支持的平台: {platform}")

    cookie_mgr = CookieManager()
    # tiktok shares douyin cookies
    cookie_platform = "douyin" if platform == "tiktok" else platform
    cookies = cookie_mgr.get(cookie_platform)
    return cls(cookies=cookies)
