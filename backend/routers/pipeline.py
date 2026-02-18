import uuid

from fastapi import APIRouter, BackgroundTasks
from pydantic import BaseModel

from backend.models.task import TaskStatus
from backend.services.pipeline import PipelineService
from backend.utils.url_parser import detect_platform

router = APIRouter()


class PipelineRequest(BaseModel):
    video_url: str
    platform: str | None = None
    enable_summary: bool = True
    enable_fact_check: bool = True


@router.post("/pipeline")
async def create_pipeline(req: PipelineRequest, background_tasks: BackgroundTasks):
    """提交视频核查任务"""
    task_id = str(uuid.uuid4())
    platform = req.platform or detect_platform(req.video_url)
    service = PipelineService()
    background_tasks.add_task(
        service.run, task_id, req.video_url, platform,
        enable_summary=req.enable_summary,
        enable_fact_check=req.enable_fact_check,
    )
    return {"task_id": task_id, "status": TaskStatus.PENDING}


@router.get("/pipeline/{task_id}")
async def get_pipeline_status(task_id: str):
    """查询任务状态"""
    service = PipelineService()
    result = service.get_status(task_id)
    if result is None:
        return {"error": "Task not found", "task_id": task_id}
    return result
