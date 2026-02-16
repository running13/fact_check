from fastapi import FastAPI, UploadFile, File

from whisper_service.transcriber import MLXTranscriber

app = FastAPI(title="Fact Check Whisper Service")
transcriber = MLXTranscriber()


@app.post("/transcribe")
async def transcribe(file: UploadFile = File(...)):
    return await transcriber.transcribe(file)


@app.get("/health")
def health():
    return transcriber.health_info()
