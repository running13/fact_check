import re
from urllib.parse import urlparse

import httpx


def detect_platform(url: str) -> str:
    """根据 URL 自动识别平台"""
    host = urlparse(url).hostname or url
    if "bilibili.com" in host or "b23.tv" in host:
        return "bilibili"
    elif "youtube.com" in host or "youtu.be" in host:
        return "youtube"
    elif "douyin.com" in host:
        return "douyin"
    elif "tiktok.com" in host:
        return "tiktok"
    elif "kuaishou.com" in host or "gifshow.com" in host:
        return "kuaishou"
    raise ValueError(f"无法识别的视频平台: {url}")


def _resolve_short_url(url: str) -> str:
    """Follow a single 302 redirect to get the target URL."""
    try:
        resp = httpx.head(url, follow_redirects=False, timeout=10)
        if resp.status_code in (301, 302, 303, 307, 308):
            return resp.headers.get("location", url)
    except Exception:
        pass
    return url


def extract_video_id(url: str, platform: str) -> str:
    """提取视频 ID"""
    if platform == "bilibili":
        match = re.search(r"/(BV[\w]+)", url)
        if match:
            return match.group(1)
        match = re.search(r"/av(\d+)", url)
        if match:
            return f"av{match.group(1)}"
    elif platform == "youtube":
        match = re.search(r"(?:v=|youtu\.be/)([\w-]{11})", url)
        if match:
            return match.group(1)
    elif platform in ("douyin", "tiktok"):
        match = re.search(r"/video/(\d+)", url)
        if match:
            return match.group(1)
        # 抖音短链 (v.douyin.com/xxx) → 302 解析真实 URL
        resolved = _resolve_short_url(url)
        match = re.search(r"/video/(\d+)", resolved)
        if match:
            return match.group(1)
    elif platform == "kuaishou":
        match = re.search(r"/short-video/([\w]+)", url)
        if match:
            return match.group(1)
    raise ValueError(f"无法从 URL 提取视频 ID: {url}")
