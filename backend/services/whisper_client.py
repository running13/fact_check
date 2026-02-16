from pathlib import Path

import httpx

from backend.models.transcript import TranscriptResult, TranscriptSegment


class WhisperClient:
    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip("/")

    async def transcribe(self, audio_path: str) -> TranscriptResult:
        async with httpx.AsyncClient(timeout=600) as client:
            with open(audio_path, "rb") as f:
                resp = await client.post(
                    f"{self.base_url}/transcribe",
                    files={"file": (Path(audio_path).name, f, "audio/mpeg")},
                )
                resp.raise_for_status()
            data = resp.json()
            return TranscriptResult(
                language=data["language"],
                full_text=data["full_text"],
                segments=[TranscriptSegment(**s) for s in data["segments"]],
            )

    async def is_available(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                resp = await client.get(f"{self.base_url}/health")
                return resp.status_code == 200
        except Exception:
            return False
