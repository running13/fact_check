import re
from datetime import datetime, timezone

from notion_client import AsyncClient


class NotionService:
    def __init__(self, token: str, parent_page_id: str):
        self.client = AsyncClient(auth=token)
        self.parent_page_id = parent_page_id

    MAX_BLOCKS_PER_REQUEST = 100

    async def create_page(self, record: dict) -> str | None:
        """Create a formatted Notion sub-page for a fact-check/summary record.

        Returns the created page URL, or None on failure.
        Handles the Notion API limit of 100 children blocks per request
        by creating the page with the first batch, then appending the rest.
        """
        try:
            title = self._build_page_title(record)
            children = self._build_children_blocks(record)
            icon = "🎬" if record.get("type") == "video" else "📝"

            limit = self.MAX_BLOCKS_PER_REQUEST
            response = await self.client.pages.create(
                parent={"page_id": self.parent_page_id},
                icon={"type": "emoji", "emoji": icon},
                properties={
                    "title": [{"text": {"content": title}}],
                },
                children=children[:limit],
            )
            page_id = response["id"]

            # Append remaining blocks in batches
            for i in range(limit, len(children), limit):
                await self.client.blocks.children.append(
                    block_id=page_id,
                    children=children[i:i + limit],
                )

            return response.get("url")
        except Exception as e:
            print(f"[Notion] Failed to create page: {e}")
            return None

    async def test_connection(self) -> dict:
        """Test the connection by retrieving the parent page."""
        try:
            page = await self.client.pages.retrieve(page_id=self.parent_page_id)
            # Extract page title
            title_prop = page.get("properties", {}).get("title", {})
            if isinstance(title_prop, dict):
                title_arr = title_prop.get("title", [])
            else:
                title_arr = []
            page_title = "".join(
                t.get("plain_text", "") for t in title_arr
            ) or "Untitled"
            return {"ok": True, "page_title": page_title}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def _build_page_title(self, record: dict) -> str:
        timestamp = record.get("timestamp", "")
        try:
            dt = datetime.fromisoformat(timestamp)
            date_str = dt.strftime("%Y-%m-%d")
        except (ValueError, TypeError):
            date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if record.get("type") == "video":
            label = record.get("video_title") or record.get("input", "")[:30]
        else:
            label = (record.get("input") or "")[:30]
        return f"[{date_str}] {label}"

    def _build_children_blocks(self, record: dict) -> list[dict]:
        blocks: list[dict] = []

        # -- Basic info section --
        blocks.append(_heading("基本信息", level=2))

        record_type = record.get("type", "text")
        source = record.get("source", "web")
        timestamp = record.get("timestamp", "")
        try:
            dt = datetime.fromisoformat(timestamp)
            time_str = dt.strftime("%Y-%m-%d %H:%M")
        except (ValueError, TypeError):
            time_str = timestamp

        status = record.get("status", "")
        status_emoji = "✅" if status == "success" else "❌"

        info_lines = [
            f"类型：{record_type}",
        ]
        if record_type == "video" and record.get("platform"):
            info_lines.append(f"平台：{record['platform']}")
        info_lines.append(f"来源：{source}")
        info_lines.append(f"时间：{time_str}")
        info_lines.append(f"状态：{status_emoji} {status}")

        for line in info_lines:
            blocks.append(_bulleted_list_item(line))

        blocks.append(_divider())

        # -- Images section (if present) --
        images = record.get("images")
        if images:
            blocks.append(_heading("附件图片", level=2))
            blocks.append(_callout(
                f"本次核查包含 {len(images)} 张图片，图片存储在本地服务器，"
                "Notion API 暂不支持上传本地文件。",
                emoji="🖼️",
            ))
            for idx, img_path in enumerate(images, 1):
                blocks.append(_bulleted_list_item(f"图片 {idx}：{img_path}"))
            blocks.append(_divider())

        # -- Opinion summary section --
        summary = record.get("summary")
        if summary:
            blocks.append(_heading("观点总结", level=2))
            blocks.extend(_markdown_to_blocks(summary))
            blocks.append(_divider())

        # -- Fact check section --
        fact_check = record.get("fact_check")
        if fact_check:
            blocks.append(_heading("事实核查", level=2))
            blocks.extend(_markdown_to_blocks(fact_check))
            blocks.append(_divider())

        # -- Transcript section (video only, in toggle) --
        transcript = record.get("transcript")
        if record_type == "video" and transcript:
            blocks.append(_heading("原始文稿", level=2))
            toggle_children = _split_paragraphs(transcript)
            # Toggle blocks also have a 100-children limit;
            # split into multiple toggles if needed.
            limit = 100
            for i in range(0, len(toggle_children), limit):
                label = "点击展开转录文本" if i == 0 else f"转录文本（续 {i // limit + 1}）"
                blocks.append({
                    "object": "block",
                    "type": "toggle",
                    "toggle": {
                        "rich_text": [_plain("点击展开转录文本" if i == 0 else f"转录文本（续 {i // limit + 1}）")],
                        "children": toggle_children[i:i + limit],
                    },
                })

        return blocks


# ---- Inline markdown → Notion rich_text ----

# Each pattern captures the inner text in a named group: _inner_XXX
_INLINE_RE = re.compile(
    r"\*\*\*(?P<_inner_bold_italic>.+?)\*\*\*"     # ***bold italic***
    r"|\*\*(?P<_inner_bold>.+?)\*\*"                # **bold**
    r"|\*(?P<_inner_italic>.+?)\*"                   # *italic*
    r"|`(?P<_inner_code>.+?)`"                       # `code`
    r"|~~(?P<_inner_strike>.+?)~~"                   # ~~strikethrough~~
    r"|\[(?P<_inner_link_text>[^\]]+)\]\((?P<_inner_link_url>[^)]+)\)"  # [text](url)
)


def _parse_inline(text: str) -> list[dict]:
    """Parse inline markdown into a list of Notion rich_text objects."""
    segments: list[dict] = []
    last_end = 0

    for m in _INLINE_RE.finditer(text):
        # Plain text before this match
        if m.start() > last_end:
            segments.extend(_chunk_plain(text[last_end:m.start()]))

        if m.group("_inner_bold_italic") is not None:
            segments.extend(_chunk_annotated(m.group("_inner_bold_italic"), bold=True, italic=True))
        elif m.group("_inner_bold") is not None:
            segments.extend(_chunk_annotated(m.group("_inner_bold"), bold=True))
        elif m.group("_inner_italic") is not None:
            segments.extend(_chunk_annotated(m.group("_inner_italic"), italic=True))
        elif m.group("_inner_code") is not None:
            segments.extend(_chunk_annotated(m.group("_inner_code"), code=True))
        elif m.group("_inner_strike") is not None:
            segments.extend(_chunk_annotated(m.group("_inner_strike"), strikethrough=True))
        elif m.group("_inner_link_text") is not None:
            segments.extend(_chunk_link(m.group("_inner_link_text"), m.group("_inner_link_url")))

        last_end = m.end()

    # Trailing plain text
    if last_end < len(text):
        segments.extend(_chunk_plain(text[last_end:]))

    return segments or [_plain("")]


def _plain(content: str) -> dict:
    """Single plain rich_text object (max 2000 chars)."""
    return {"type": "text", "text": {"content": content[:2000]}}


def _chunk_plain(text: str) -> list[dict]:
    """Split plain text into ≤2000-char rich_text objects."""
    return [_plain(text[i:i + 2000]) for i in range(0, len(text), 2000)] if text else []


def _chunk_annotated(text: str, *, bold=False, italic=False,
                     code=False, strikethrough=False) -> list[dict]:
    """Split annotated text into ≤2000-char rich_text objects."""
    annotations = {}
    if bold:
        annotations["bold"] = True
    if italic:
        annotations["italic"] = True
    if code:
        annotations["code"] = True
    if strikethrough:
        annotations["strikethrough"] = True

    chunks = []
    for i in range(0, max(len(text), 1), 2000):
        rt = {"type": "text", "text": {"content": text[i:i + 2000]}}
        rt["annotations"] = annotations
        chunks.append(rt)
    return chunks


def _chunk_link(text: str, url: str) -> list[dict]:
    """Create a link rich_text object."""
    return [{
        "type": "text",
        "text": {"content": text[:2000], "link": {"url": url}},
    }]


# ---- Block-level markdown → Notion blocks ----

def _markdown_to_blocks(markdown_text: str) -> list[dict]:
    """Convert markdown text to a list of Notion blocks.

    Handles headings, bullet lists, numbered lists, blockquotes,
    horizontal rules, and paragraphs. Inline formatting (**bold**,
    *italic*, `code`, ~~strike~~, [link](url)) is preserved.
    """
    blocks: list[dict] = []
    lines = markdown_text.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]

        # Horizontal rule: --- or ***  or ___
        if re.match(r"^(\*{3,}|-{3,}|_{3,})\s*$", line):
            blocks.append(_divider())
            i += 1
            continue

        # Heading: # / ## / ### / ####+ (Notion only supports h1-h3, clamp ####+ to h3)
        m = re.match(r"^(#{1,})\s+(.*)", line)
        if m:
            level = min(len(m.group(1)), 3)
            blocks.append(_heading(m.group(2).strip(), level=level))
            i += 1
            continue

        # Bullet list item: - or * (but not ---, ***, etc.)
        m = re.match(r"^[\-\*]\s+(.*)", line)
        if m:
            blocks.append(_bulleted_list_item(m.group(1).strip()))
            i += 1
            continue

        # Numbered list item: 1.
        m = re.match(r"^\d+\.\s+(.*)", line)
        if m:
            blocks.append(_numbered_list_item(m.group(1).strip()))
            i += 1
            continue

        # Blockquote: >
        m = re.match(r"^>\s?(.*)", line)
        if m:
            quote_lines = [m.group(1)]
            i += 1
            while i < len(lines) and re.match(r"^>\s?(.*)", lines[i]):
                quote_lines.append(re.match(r"^>\s?(.*)", lines[i]).group(1))
                i += 1
            blocks.append(_quote("\n".join(quote_lines)))
            continue

        # Empty line — skip
        if not line.strip():
            i += 1
            continue

        # Paragraph: collect contiguous non-empty, non-special lines
        para_lines = []
        while (i < len(lines)
               and lines[i].strip()
               and not re.match(r"^(#{1,}\s|[\-\*]\s|\d+\.\s|>\s?|(\*{3,}|-{3,}|_{3,})\s*$)", lines[i])):
            para_lines.append(lines[i])
            i += 1
        text = "\n".join(para_lines)
        blocks.append(_rich_paragraph(text))
        continue

    return blocks


# ---- Notion block builders (with inline formatting) ----

def _rich_paragraph(text: str) -> dict:
    """Paragraph block with inline markdown formatting."""
    return {
        "object": "block",
        "type": "paragraph",
        "paragraph": {"rich_text": _parse_inline(text)},
    }


def _heading(text: str, level: int = 2) -> dict:
    htype = f"heading_{level}"
    return {
        "object": "block",
        "type": htype,
        htype: {"rich_text": _parse_inline(text)},
    }


def _bulleted_list_item(text: str) -> dict:
    return {
        "object": "block",
        "type": "bulleted_list_item",
        "bulleted_list_item": {"rich_text": _parse_inline(text)},
    }


def _numbered_list_item(text: str) -> dict:
    return {
        "object": "block",
        "type": "numbered_list_item",
        "numbered_list_item": {"rich_text": _parse_inline(text)},
    }


def _quote(text: str) -> dict:
    return {
        "object": "block",
        "type": "quote",
        "quote": {"rich_text": _parse_inline(text)},
    }


def _divider() -> dict:
    return {"object": "block", "type": "divider", "divider": {}}


def _callout(text: str, emoji: str = "💡") -> dict:
    return {
        "object": "block",
        "type": "callout",
        "callout": {
            "rich_text": _parse_inline(text),
            "icon": {"type": "emoji", "emoji": emoji},
        },
    }


def _split_paragraphs(text: str) -> list[dict]:
    """Split long plain text into paragraph blocks (for transcripts)."""
    blocks = []
    parts = re.split(r"\n{2,}", text)
    for part in parts:
        part = part.strip()
        if part:
            blocks.append(_rich_paragraph(part))
    return blocks or [_rich_paragraph("")]
