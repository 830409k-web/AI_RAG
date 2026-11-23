from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

from app.config import settings
from app.db.session import SessionLocal
from app.services.document_processor import process_documents
from app.services.drive_sync import sync_drive_documents

logger = logging.getLogger(__name__)

_scheduler: BackgroundScheduler | None = None
_lock = threading.Lock()
_state: dict[str, Any] = {
    "enabled": False,
    "interval_minutes": 0,
    "running": False,
    "last_started_at": None,
    "last_finished_at": None,
    "last_status": "idle",
    "last_error": None,
    "last_sync": None,
    "last_process": None,
}


def get_scheduler_status() -> dict[str, Any]:
    jobs = []
    if _scheduler is not None:
        for job in _scheduler.get_jobs():
            jobs.append(
                {
                    "id": job.id,
                    "next_run_time": job.next_run_time.isoformat()
                    if job.next_run_time
                    else None,
                }
            )
    return {
        **_state,
        "jobs": jobs,
    }


def start_scheduler() -> None:
    global _scheduler

    _state["enabled"] = bool(settings.drive_sync_enabled)
    _state["interval_minutes"] = int(settings.drive_sync_interval_minutes)

    if not settings.drive_sync_enabled:
        logger.info("Drive 자동 동기화 비활성 (DRIVE_SYNC_ENABLED=false)")
        return

    if _scheduler is not None and _scheduler.running:
        return

    minutes = max(5, int(settings.drive_sync_interval_minutes))
    _state["interval_minutes"] = minutes

    scheduler = BackgroundScheduler(timezone="Asia/Seoul")
    scheduler.add_job(
        run_drive_pipeline,
        trigger=IntervalTrigger(minutes=minutes),
        id="drive_sync_process",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=60 * 30,
    )
    scheduler.start()
    _scheduler = scheduler
    logger.info("Drive 자동 동기화 시작: %s분 간격", minutes)

    # 기동 직후 1회 (백그라운드)
    threading.Thread(target=run_drive_pipeline, name="drive-sync-startup", daemon=True).start()


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
        logger.info("Drive 자동 동기화 중지")


def reschedule_scheduler(*, run_immediately: bool = False) -> None:
    """설정 변경 후 스케줄러를 현재 settings 기준으로 다시 맞춥니다."""
    global _scheduler

    _state["enabled"] = bool(settings.drive_sync_enabled)
    minutes = max(5, int(settings.drive_sync_interval_minutes))
    _state["interval_minutes"] = minutes

    if not settings.drive_sync_enabled:
        if _scheduler is not None and _scheduler.running:
            try:
                _scheduler.remove_job("drive_sync_process")
            except Exception:  # noqa: BLE001
                pass
        logger.info("Drive 자동 동기화 비활성으로 전환")
        return

    if _scheduler is None or not _scheduler.running:
        start_scheduler()
        return

    _scheduler.add_job(
        run_drive_pipeline,
        trigger=IntervalTrigger(minutes=minutes),
        id="drive_sync_process",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=60 * 30,
    )
    logger.info("Drive 자동 동기화 재등록: %s분 간격", minutes)
    if run_immediately:
        threading.Thread(
            target=run_drive_pipeline,
            name="drive-sync-reschedule",
            daemon=True,
        ).start()


def run_drive_pipeline() -> dict[str, Any]:
    if not _lock.acquire(blocking=False):
        logger.info("이전 Drive 작업이 아직 진행 중이라 이번 주기를 건너뜁니다.")
        return {"status": "skipped", "reason": "already_running"}

    _state["running"] = True
    _state["last_started_at"] = _now()
    _state["last_status"] = "running"
    _state["last_error"] = None

    db = SessionLocal()
    try:
        sync_result = sync_drive_documents(db, interactive=False)
        process_result = process_documents(db, force=False)

        payload = {
            "status": "ok" if process_result.failed == 0 and sync_result.errors == 0 else "degraded",
            "sync": sync_result.to_dict(),
            "process": process_result.to_dict(),
        }
        _state["last_sync"] = sync_result.to_dict()
        _state["last_process"] = {
            "processed": process_result.processed,
            "skipped": process_result.skipped,
            "failed": process_result.failed,
            "total_chunks": process_result.total_chunks,
        }
        _state["last_status"] = payload["status"]
        _state["last_finished_at"] = _now()
        logger.info(
            "Drive pipeline 완료: sync inserted=%s updated=%s / process processed=%s skipped=%s failed=%s",
            sync_result.inserted,
            sync_result.updated,
            process_result.processed,
            process_result.skipped,
            process_result.failed,
        )
        return payload
    except Exception as exc:  # noqa: BLE001
        _state["last_status"] = "error"
        _state["last_error"] = str(exc)
        _state["last_finished_at"] = _now()
        logger.exception("Drive pipeline 실패: %s", exc)
        return {"status": "error", "detail": str(exc)}
    finally:
        db.close()
        _state["running"] = False
        _lock.release()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
