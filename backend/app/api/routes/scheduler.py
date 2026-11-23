from fastapi import APIRouter, HTTPException

from app.services.drive_scheduler import get_scheduler_status, run_drive_pipeline

router = APIRouter(prefix="/scheduler", tags=["scheduler"])


@router.get("/drive")
def drive_scheduler_status():
    return {"status": "ok", **get_scheduler_status()}


@router.post("/drive/run")
def drive_scheduler_run_now():
    """스케줄 대기 없이 지금 바로 sync + process 1회 실행."""
    try:
        result = run_drive_pipeline()
        if result.get("status") == "skipped":
            raise HTTPException(status_code=409, detail=result.get("reason", "already_running"))
        return result
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=str(exc)) from exc
