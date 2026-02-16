import os
import tempfile

import mlx_whisper
from fastapi import UploadFile


class MLXTranscriber:
    def __init__(self):
        self.model = os.getenv("WHISPER_MODEL", "mlx-community/whisper-large-v3-turbo")

    async def transcribe(self, file: UploadFile) -> dict:
        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
            tmp.write(await file.read())
            tmp_path = tmp.name
        try:
            result = mlx_whisper.transcribe(tmp_path, path_or_hf_repo=self.model)
            segments = [
                {"start": s["start"], "end": s["end"], "text": s["text"].strip()}
                for s in result["segments"]
            ]
            return {
                "language": result.get("language", "unknown"),
                "full_text": " ".join(s["text"] for s in segments),
                "segments": segments,
            }
        finally:
            os.unlink(tmp_path)

    def health_info(self) -> dict:
        return {"status": "ok", "model": self.model, "runtime": "mlx-whisper"}
