from fastapi import APIRouter

from backend.services.history_manager import HistoryManager

router = APIRouter()
history_manager = HistoryManager()


@router.get("/history")
async def list_history():
    return history_manager.list_all()


@router.get("/history/{record_id}")
async def get_history(record_id: str):
    record = history_manager.get(record_id)
    if record is None:
        return {"error": "Record not found"}
    return record


@router.delete("/history/{record_id}")
async def delete_history(record_id: str):
    deleted = history_manager.delete(record_id)
    if not deleted:
        return {"error": "Record not found"}
    return {"ok": True}


@router.delete("/history")
async def clear_history():
    history_manager.clear()
    return {"ok": True}
