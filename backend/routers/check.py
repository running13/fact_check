import asyncio
import json
import os
import uuid

from fastapi import APIRouter, File, Form, UploadFile
from fastapi.responses import StreamingResponse

from backend.services.llm import LLMService
from backend.services.prompt_manager import PromptManager

UPLOAD_DIR = "uploads/images"

router = APIRouter()


def get_services() -> tuple[LLMService | None, PromptManager]:
    from backend.main import llm_service, prompt_manager
    return llm_service, prompt_manager


def _save_images(images: list[bytes]) -> list[str]:
    """Save image bytes to disk, return list of relative paths."""
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    paths = []
    for data in images:
        filename = f"{uuid.uuid4()}.jpg"
        path = os.path.join(UPLOAD_DIR, filename)
        with open(path, "wb") as f:
            f.write(data)
        paths.append(path)
    return paths


def _save_history(
    query: str,
    prompt_template: str,
    status: str,
    *,
    summary: str = "",
    fact_check: str = "",
    error: str = "",
    images: list[str] | None = None,
):
    from backend.routers.history import history_manager
    record: dict = {
        "type": "text",
        "input": query,
        "prompt_template": prompt_template,
        "status": status,
    }
    if summary:
        record["summary"] = summary
    if fact_check:
        record["fact_check"] = fact_check
    # backward compat: result = primary output for old display code
    primary = fact_check or summary
    if primary:
        record["result"] = primary
    if error:
        record["error"] = error
    if images:
        record["images"] = images
    history_manager.add(record)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _read_images(files: list[UploadFile]) -> list[bytes]:
    """Read uploaded image files into bytes."""
    images = []
    for f in files:
        data = await f.read()
        if data:
            images.append(data)
    return images


# ---------------------------------------------------------------------------
# GET endpoints (text-only, no images)
# ---------------------------------------------------------------------------

@router.get("/check")
async def check_fact(
    query: str,
    enable_summary: bool = False,
    enable_fact_check: bool = True,
):
    llm_service, prompt_manager = get_services()
    if not llm_service:
        return {"error": "LLM Service not initialized. Please set GOOGLE_API_KEY."}

    summary_result = ""
    check_result = ""
    try:
        if enable_summary:
            summary_result = await llm_service.get_response(
                prompt_manager.format_summary_prompt(query)
            )
        if enable_fact_check:
            if enable_summary:
                await asyncio.sleep(3)
            check_result = await llm_service.get_response(
                prompt_manager.format_prompt(query)
            )

        _save_history(
            query, prompt_manager.get_prompt(), "success",
            summary=summary_result, fact_check=check_result,
        )

        resp: dict = {}
        if summary_result:
            resp["summary"] = summary_result
        if check_result:
            resp["fact_check"] = check_result
        resp["result"] = check_result or summary_result
        return resp

    except Exception as e:
        _save_history(
            query, prompt_manager.get_prompt(), "failed",
            summary=summary_result, fact_check=check_result, error=str(e),
        )
        return {"error": str(e)}


@router.get("/check/stream")
async def stream_check_fact(
    query: str,
    enable_summary: bool = False,
    enable_fact_check: bool = True,
):
    llm_service, prompt_manager = get_services()
    if not llm_service:
        async def mock_stream():
            yield "LLM Service not initialized."
        return StreamingResponse(mock_stream(), media_type="text/plain")

    combined = enable_summary and enable_fact_check

    if combined:
        # NDJSON: each line is {"s": "summary"|"fact_check", "c": "chunk"}
        async def generate_ndjson():
            summary_result = ""
            check_result = ""
            error_msg = ""
            try:
                async for chunk in llm_service.stream_response(
                    prompt_manager.format_summary_prompt(query)
                ):
                    summary_result += chunk
                    yield json.dumps({"s": "summary", "c": chunk}, ensure_ascii=False) + "\n"
                await asyncio.sleep(3)
                async for chunk in llm_service.stream_response(
                    prompt_manager.format_prompt(query)
                ):
                    check_result += chunk
                    yield json.dumps({"s": "fact_check", "c": chunk}, ensure_ascii=False) + "\n"
            except Exception as e:
                error_msg = str(e)
                yield json.dumps({"s": "error", "c": error_msg}, ensure_ascii=False) + "\n"
            finally:
                _save_history(
                    query, prompt_manager.get_prompt(),
                    "failed" if error_msg else "success",
                    summary=summary_result, fact_check=check_result, error=error_msg,
                )

        return StreamingResponse(generate_ndjson(), media_type="application/x-ndjson")

    else:
        # Single mode — plain text (backward compat)
        async def generate_plain():
            accumulated = ""
            error_msg = ""
            try:
                if enable_summary:
                    formatted = prompt_manager.format_summary_prompt(query)
                else:
                    formatted = prompt_manager.format_prompt(query)
                async for chunk in llm_service.stream_response(formatted):
                    accumulated += chunk
                    yield chunk
            except Exception as e:
                error_msg = str(e)
                yield f"Error: {error_msg}"
            finally:
                _save_history(
                    query, prompt_manager.get_prompt(),
                    "failed" if error_msg else "success",
                    summary=accumulated if enable_summary else "",
                    fact_check=accumulated if enable_fact_check else "",
                    error=error_msg,
                )

        return StreamingResponse(generate_plain(), media_type="text/plain")


# ---------------------------------------------------------------------------
# POST endpoints (support images)
# ---------------------------------------------------------------------------

@router.post("/check")
async def check_fact_post(
    query: str = Form(""),
    enable_summary: bool = Form(False),
    enable_fact_check: bool = Form(True),
    images: list[UploadFile] = File(default=[]),
):
    llm_service, prompt_manager = get_services()
    if not llm_service:
        return {"error": "LLM Service not initialized. Please set GOOGLE_API_KEY."}

    summary_result = ""
    check_result = ""
    try:
        image_bytes = await _read_images(images)
        image_paths = _save_images(image_bytes) if image_bytes else []

        if enable_summary:
            prompt = prompt_manager.format_summary_prompt(query) if query else prompt_manager.get_summary_prompt()
            contents = llm_service.build_multimodal(prompt, image_bytes)
            summary_result = await llm_service.get_response(contents)

        if enable_fact_check:
            if enable_summary:
                await asyncio.sleep(3)
            prompt = prompt_manager.format_prompt(query) if query else prompt_manager.get_prompt()
            contents = llm_service.build_multimodal(prompt, image_bytes)
            check_result = await llm_service.get_response(contents)

        _save_history(
            query or "[image]", prompt_manager.get_prompt(), "success",
            summary=summary_result, fact_check=check_result, images=image_paths,
        )

        resp: dict = {}
        if summary_result:
            resp["summary"] = summary_result
        if check_result:
            resp["fact_check"] = check_result
        resp["result"] = check_result or summary_result
        return resp

    except Exception as e:
        _save_history(
            query or "[image]", prompt_manager.get_prompt(), "failed",
            summary=summary_result, fact_check=check_result, error=str(e),
            images=locals().get("image_paths", []),
        )
        return {"error": str(e)}


@router.post("/check/stream")
async def stream_check_fact_post(
    query: str = Form(""),
    enable_summary: bool = Form(False),
    enable_fact_check: bool = Form(True),
    images: list[UploadFile] = File(default=[]),
):
    llm_service, prompt_manager = get_services()
    if not llm_service:
        async def mock_stream():
            yield "LLM Service not initialized."
        return StreamingResponse(mock_stream(), media_type="text/plain")

    image_bytes = await _read_images(images)
    image_paths = _save_images(image_bytes) if image_bytes else []
    combined = enable_summary and enable_fact_check

    if combined:
        async def generate_ndjson():
            summary_result = ""
            check_result = ""
            error_msg = ""
            try:
                prompt = prompt_manager.format_summary_prompt(query) if query else prompt_manager.get_summary_prompt()
                contents = llm_service.build_multimodal(prompt, image_bytes)
                async for chunk in llm_service.stream_response(contents):
                    summary_result += chunk
                    yield json.dumps({"s": "summary", "c": chunk}, ensure_ascii=False) + "\n"
                await asyncio.sleep(3)
                prompt = prompt_manager.format_prompt(query) if query else prompt_manager.get_prompt()
                contents = llm_service.build_multimodal(prompt, image_bytes)
                async for chunk in llm_service.stream_response(contents):
                    check_result += chunk
                    yield json.dumps({"s": "fact_check", "c": chunk}, ensure_ascii=False) + "\n"
            except Exception as e:
                error_msg = str(e)
                yield json.dumps({"s": "error", "c": error_msg}, ensure_ascii=False) + "\n"
            finally:
                _save_history(
                    query or "[image]", prompt_manager.get_prompt(),
                    "failed" if error_msg else "success",
                    summary=summary_result, fact_check=check_result,
                    error=error_msg, images=image_paths,
                )

        return StreamingResponse(generate_ndjson(), media_type="application/x-ndjson")

    else:
        async def generate_plain():
            accumulated = ""
            error_msg = ""
            try:
                if enable_summary:
                    prompt = prompt_manager.format_summary_prompt(query) if query else prompt_manager.get_summary_prompt()
                else:
                    prompt = prompt_manager.format_prompt(query) if query else prompt_manager.get_prompt()
                contents = llm_service.build_multimodal(prompt, image_bytes)
                async for chunk in llm_service.stream_response(contents):
                    accumulated += chunk
                    yield chunk
            except Exception as e:
                error_msg = str(e)
                yield f"Error: {error_msg}"
            finally:
                _save_history(
                    query or "[image]", prompt_manager.get_prompt(),
                    "failed" if error_msg else "success",
                    summary=accumulated if enable_summary else "",
                    fact_check=accumulated if enable_fact_check else "",
                    error=error_msg, images=image_paths,
                )

        return StreamingResponse(generate_plain(), media_type="text/plain")
