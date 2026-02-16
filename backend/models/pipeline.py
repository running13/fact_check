from pydantic import BaseModel


class PipelineRequest(BaseModel):
    video_url: str
    platform: str | None = None


class PipelineResult(BaseModel):
    task_id: str
    status: str
    video_title: str = ""
    platform: str = ""
    transcript: str = ""
    fact_check: str = ""
    error: str = ""
