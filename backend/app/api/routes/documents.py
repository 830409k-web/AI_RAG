from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.db.models.document import Document, DocumentStatus
from app.db.session import get_db
from app.integrations.google_drive.google_drive_auth import GoogleDriveAuthError
from app.integrations.google_drive.google_drive_service import GoogleDriveService

router = APIRouter(prefix="/documents", tags=["documents"])


@router.get("/{document_id}/open")
def open_document(document_id: int, db: Session = Depends(get_db)):
    """Drive 원문 링크(있으면)를 반환합니다."""
    doc = db.get(Document, document_id)
    if doc is None or doc.status != DocumentStatus.ACTIVE.value:
        raise HTTPException(status_code=404, detail="문서를 찾을 수 없습니다.")
    if not doc.source_url:
        raise HTTPException(status_code=404, detail="원문 링크가 없습니다.")
    return {
        "status": "ok",
        "document_id": doc.id,
        "title": doc.title,
        "open_url": doc.source_url,
    }


@router.get("/{document_id}/download")
def download_document(document_id: int, db: Session = Depends(get_db)):
    """근거 문서를 Drive에서 받아 브라우저 다운로드로 전달합니다."""
    doc = db.get(Document, document_id)
    if doc is None or doc.status != DocumentStatus.ACTIVE.value:
        raise HTTPException(status_code=404, detail="문서를 찾을 수 없습니다.")
    if not doc.source_file_id:
        raise HTTPException(status_code=404, detail="다운로드할 파일 ID가 없습니다.")

    try:
        drive = GoogleDriveService(interactive=False)
        path, mime = drive.download_file(doc.source_file_id, doc.title)
    except GoogleDriveAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"다운로드 실패: {exc}") from exc

    file_path = Path(path)
    if not file_path.exists():
        raise HTTPException(status_code=502, detail="다운로드 파일이 생성되지 않았습니다.")

    filename = _download_filename(doc.title or "", file_path)
    headers = {
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"
    }
    return FileResponse(
        path=str(file_path),
        media_type=mime or "application/octet-stream",
        filename=filename,
        headers=headers,
    )


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip() or "document"
    return cleaned[:180]


def _download_filename(title: str, file_path: Path) -> str:
    """제목에 확장자가 없으면 실제 다운로드 파일 확장자를 붙입니다."""
    base = _safe_filename(title)
    suffix = file_path.suffix
    if suffix and not Path(base).suffix:
        return f"{base}{suffix}"
    if not Path(base).suffix and suffix:
        return _safe_filename(file_path.name)
    return base or _safe_filename(file_path.name)
