import os
import uuid

from fastapi import APIRouter, File, Form, UploadFile
from fastapi.responses import StreamingResponse

from backend.services.llm import LLMService, build_multimodal_contents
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


def _save_history(query: str, prompt_template: str, status: str, result: str = "", error: str = "", images: list[str] | None = None):
    from backend.routers.history import history_manager
    record = {
        "type": "text",
        "input": query,
        "prompt_template": prompt_template,
        "status": status,
    }
    if result:
        record["result"] = result
    if error:
        record["error"] = error
    if images:
        record["images"] = images
    history_manager.add(record)


@router.get("/check")
async def check_fact(query: str):
    llm_service, prompt_manager = get_services()
    if not llm_service:
        return {"error": "LLM Service not initialized. Please set GOOGLE_API_KEY."}
    try:
        formatted_prompt = prompt_manager.format_prompt(query)
        response = await llm_service.get_response(formatted_prompt)
        _save_history(query, prompt_manager.get_prompt(), "success", result=response)
        return {"result": response}
    except Exception as e:
        _save_history(query, prompt_manager.get_prompt(), "failed", error=str(e))
        return {"error": str(e)}


@router.get("/check/stream")
async def stream_check_fact(query: str):
    llm_service, prompt_manager = get_services()
    if not llm_service:
        async def mock_stream():
            yield "LLM "
            yield "Service "
            yield "not "
            yield "initialized."
        return StreamingResponse(mock_stream(), media_type="text/plain")

    async def generate():
        accumulated = ""
        error_msg = ""
        try:
            formatted_prompt = prompt_manager.format_prompt(query)
            async for chunk in llm_service.stream_response(formatted_prompt):
                accumulated += chunk
                yield chunk
        except Exception as e:
            error_msg = str(e)
            yield f"Error: {error_msg}"
        finally:
            _save_history(
                query,
                prompt_manager.get_prompt(),
                "failed" if error_msg else "success",
                result=accumulated,
                error=error_msg,
            )

    return StreamingResponse(generate(), media_type="text/plain")


async def _read_images(files: list[UploadFile]) -> list[bytes]:
    """Read uploaded image files into bytes."""
    images = []
    for f in files:
        data = await f.read()
        if data:
            images.append(data)
    return images


@router.post("/check")
async def check_fact_post(
    query: str = Form(""),
    images: list[UploadFile] = File(default=[]),
):
    llm_service, prompt_manager = get_services()
    if not llm_service:
        return {"error": "LLM Service not initialized. Please set GOOGLE_API_KEY."}
    try:
        image_bytes = await _read_images(images)
        image_paths = _save_images(image_bytes) if image_bytes else []
        formatted_prompt = prompt_manager.format_prompt(query) if query else prompt_manager.get_prompt()
        contents = build_multimodal_contents(formatted_prompt, image_bytes)
        response = await llm_service.get_response(contents)
        _save_history(query or "[image]", prompt_manager.get_prompt(), "success", result=response, images=image_paths)
        return {"result": response}
    except Exception as e:
        _save_history(query or "[image]", prompt_manager.get_prompt(), "failed", error=str(e), images=locals().get("image_paths", []))
        return {"error": str(e)}


@router.post("/check/stream")
async def stream_check_fact_post(
    query: str = Form(""),
    images: list[UploadFile] = File(default=[]),
):
    llm_service, prompt_manager = get_services()
    if not llm_service:
        async def mock_stream():
            yield "LLM "
            yield "Service "
            yield "not "
            yield "initialized."
        return StreamingResponse(mock_stream(), media_type="text/plain")

    image_bytes = await _read_images(images)
    image_paths = _save_images(image_bytes) if image_bytes else []

    async def generate():
        accumulated = ""
        error_msg = ""
        try:
            formatted_prompt = prompt_manager.format_prompt(query) if query else prompt_manager.get_prompt()
            contents = build_multimodal_contents(formatted_prompt, image_bytes)
            async for chunk in llm_service.stream_response(contents):
                accumulated += chunk
                yield chunk
        except Exception as e:
            error_msg = str(e)
            yield f"Error: {error_msg}"
        finally:
            _save_history(
                query or "[image]",
                prompt_manager.get_prompt(),
                "failed" if error_msg else "success",
                result=accumulated,
                error=error_msg,
                images=image_paths,
            )

    return StreamingResponse(generate(), media_type="text/plain")
