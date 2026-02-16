"""Feishu interactive card template builder.

Generates card JSON for different fact-check stages and results.
Card spec: https://open.feishu.cn/document/common-capabilities/message-card

Feishu card markdown only supports a subset of standard markdown:
  Supported: **bold**, *italic*, ~~strikethrough~~, [link](url), lists, `code`
  NOT supported: # headings, --- horizontal rules, tables, images
We convert unsupported syntax before embedding in cards.
"""

import re

from backend.models.task import TaskStatus

# Each card element has ~30KB limit; keep each chunk well under that.
_CHUNK_SIZE = 2000

# Map pipeline status to progress display
_VIDEO_STAGES = [
    (TaskStatus.DOWNLOADING, "下载"),
    (TaskStatus.TRANSCRIBING, "转写"),
    (TaskStatus.FACT_CHECKING, "核查"),
    (TaskStatus.SUCCESS, "完成"),
]


# ── Markdown conversion ────────────────────────────────────────────────────


def _convert_markdown(text: str) -> str:
    """Convert standard markdown to Feishu card-compatible markdown.

    Transformations:
      - ``# heading``  →  ``**heading**``  (all levels)
      - ``---`` / ``***`` / ``___``  →  removed (blank line)
      - ``| table |``  →  plain-text rows
      - ``> blockquote``  →  keep text, strip ``>`` prefix
    """
    lines = text.split("\n")
    result: list[str] = []
    in_table = False

    for line in lines:
        stripped = line.strip()

        # Horizontal rule: --- / *** / ___ (3+ chars, optionally spaced)
        if re.match(r'^[-*_]{3,}\s*$', stripped):
            result.append("")
            continue

        # Heading: # ... → **...**
        m = re.match(r'^(#{1,6})\s+(.+)$', stripped)
        if m:
            result.append(f"**{m.group(2).strip()}**")
            continue

        # Table separator row: |---|---|
        if re.match(r'^\|[\s\-:|]+\|$', stripped):
            in_table = True
            continue

        # Table data row: | cell | cell |
        if stripped.startswith("|") and stripped.endswith("|"):
            in_table = True
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            result.append("  ".join(cells))
            continue

        if in_table and not stripped.startswith("|"):
            in_table = False

        # Blockquote: > text → text
        if stripped.startswith(">"):
            result.append(re.sub(r'^>\s?', '', line))
            continue

        result.append(line)

    return "\n".join(result)


# ── Content splitting ───────────────────────────────────────────────────────


def _split_content(text: str, chunk_size: int = _CHUNK_SIZE) -> list[str]:
    """Split long text into chunks, preferring paragraph boundaries.

    Returns a list of 1+ strings, each ≤ chunk_size characters.
    """
    if len(text) <= chunk_size:
        return [text]

    chunks: list[str] = []
    remaining = text

    while remaining:
        if len(remaining) <= chunk_size:
            chunks.append(remaining)
            break

        # Try to split at a paragraph break (double newline)
        cut = remaining.rfind("\n\n", 0, chunk_size)
        if cut > chunk_size // 4:
            chunks.append(remaining[:cut].rstrip())
            remaining = remaining[cut:].lstrip("\n")
            continue

        # Fallback: split at single newline
        cut = remaining.rfind("\n", 0, chunk_size)
        if cut > chunk_size // 4:
            chunks.append(remaining[:cut].rstrip())
            remaining = remaining[cut:].lstrip("\n")
            continue

        # Last resort: hard cut
        chunks.append(remaining[:chunk_size])
        remaining = remaining[chunk_size:]

    return chunks


# ── Progress display ────────────────────────────────────────────────────────


def _progress_text(current_status: TaskStatus) -> str:
    """Build a progress-bar string with the current stage highlighted.

    Example: ~~下载~~ → **▶ 转写** → 核查 → 完成
    """
    parts: list[str] = []
    found = False
    for status, label in _VIDEO_STAGES:
        if status == current_status:
            parts.append(f"**▶ {label}**")
            found = True
        elif found:
            parts.append(label)
        else:
            parts.append(f"~~{label}~~")
    return " → ".join(parts)


def _header_color(status: TaskStatus) -> str:
    if status == TaskStatus.SUCCESS:
        return "green"
    if status == TaskStatus.FAILED:
        return "red"
    return "blue"


# ── Card builders ───────────────────────────────────────────────────────────


def build_progress_card(
    status: TaskStatus,
    video_url: str,
    message: str = "",
    result: str = "",
) -> dict:
    """Build a card for video fact-check progress updates.

    When the result fits in one card, returns a single card dict.
    The ``result`` text is converted for Feishu compatibility.
    For overflow content, callers should use ``build_continuation_cards()``.
    """
    color = _header_color(status)
    header_title = "视频事实核查"
    if status == TaskStatus.FAILED:
        header_title = "视频事实核查 - 失败"
    elif status == TaskStatus.SUCCESS:
        header_title = "视频事实核查 - 完成"

    elements: list[dict] = []

    # Video URL
    elements.append({
        "tag": "markdown",
        "content": f"**视频链接:** {video_url}",
    })

    # Progress bar
    if status not in (TaskStatus.SUCCESS, TaskStatus.FAILED):
        elements.append({
            "tag": "markdown",
            "content": _progress_text(status),
        })

    # Error message
    if status == TaskStatus.FAILED and message:
        elements.append({
            "tag": "markdown",
            "content": f"**错误信息:** {message}",
        })

    # Result — first chunk goes into this card
    if status == TaskStatus.SUCCESS and result:
        converted = _convert_markdown(result)
        chunks = _split_content(converted)
        elements.append({"tag": "hr"})
        elements.append({
            "tag": "markdown",
            "content": chunks[0],
        })
        if len(chunks) > 1:
            elements.append({
                "tag": "markdown",
                "content": f"*...续 {len(chunks) - 1} 条消息*",
            })

    return {
        "header": {
            "template": color,
            "title": {"tag": "plain_text", "content": header_title},
        },
        "elements": elements,
    }


def build_continuation_cards(result: str) -> list[dict]:
    """Build follow-up cards for content that overflows the first card.

    Returns a (possibly empty) list of card dicts for chunks 2..N.
    """
    converted = _convert_markdown(result)
    chunks = _split_content(converted)

    if len(chunks) <= 1:
        return []

    cards: list[dict] = []
    for i, chunk in enumerate(chunks[1:], start=2):
        cards.append({
            "header": {
                "template": "green",
                "title": {"tag": "plain_text", "content": f"核查结果 ({i}/{len(chunks)})"},
            },
            "elements": [
                {"tag": "markdown", "content": chunk},
            ],
        })
    return cards


def build_text_result_card(query: str, result: str, success: bool) -> dict:
    """Build a card for text fact-check results (first chunk)."""
    color = "green" if success else "red"
    header_title = "事实核查结果" if success else "事实核查 - 失败"

    elements: list[dict] = []

    elements.append({
        "tag": "markdown",
        "content": f"**查询:** {query}",
    })

    if success:
        converted = _convert_markdown(result)
        chunks = _split_content(converted)
        elements.append({"tag": "hr"})
        elements.append({
            "tag": "markdown",
            "content": chunks[0],
        })
        if len(chunks) > 1:
            elements.append({
                "tag": "markdown",
                "content": f"*...续 {len(chunks) - 1} 条消息*",
            })
    else:
        elements.append({
            "tag": "markdown",
            "content": f"**错误:** {result}",
        })

    return {
        "header": {
            "template": color,
            "title": {"tag": "plain_text", "content": header_title},
        },
        "elements": elements,
    }


def build_text_continuation_cards(result: str) -> list[dict]:
    """Build follow-up cards for text fact-check overflow."""
    converted = _convert_markdown(result)
    chunks = _split_content(converted)

    if len(chunks) <= 1:
        return []

    cards: list[dict] = []
    for i, chunk in enumerate(chunks[1:], start=2):
        cards.append({
            "header": {
                "template": "green",
                "title": {"tag": "plain_text", "content": f"核查结果 ({i}/{len(chunks)})"},
            },
            "elements": [
                {"tag": "markdown", "content": chunk},
            ],
        })
    return cards


def build_processing_card(query: str) -> dict:
    """Build a 'processing' card shown while text check is in progress."""
    return {
        "header": {
            "template": "blue",
            "title": {"tag": "plain_text", "content": "事实核查 - 处理中"},
        },
        "elements": [
            {
                "tag": "markdown",
                "content": f"**查询:** {query}\n\n正在核查中，请稍候...",
            },
        ],
    }
