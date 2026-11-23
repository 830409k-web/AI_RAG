from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import settings
from app.db.session import get_db
from app.integrations.google_drive.google_drive_auth import (
    clear_token_file,
    get_auth_status,
)
from app.integrations.google_drive.google_drive_service import GoogleDriveService
from app.services.drive_scheduler import get_scheduler_status, reschedule_scheduler
from app.services.settings_store import (
    EDITABLE_SPEC,
    public_settings_payload,
    upsert_settings,
)

router = APIRouter(prefix="/api/settings", tags=["settings"])

COOKIE_NAME = "rag_settings_session"
SESSION_MAX_AGE = 60 * 60 * 12  # 12h


class LoginBody(BaseModel):
    password: str = Field(..., min_length=1)


class ChangePasswordBody(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=4, max_length=128)
    new_password_confirm: str = Field(..., min_length=4, max_length=128)


class SettingsUpdateBody(BaseModel):
    app_display_name: str | None = Field(None, min_length=1, max_length=40)
    gemini_chat_model: str | None = None
    gemini_ocr_model: str | None = None
    gemini_api_key: str | None = None
    gemini_api_key_2: str | None = None
    gemini_api_key_3: str | None = None
    gemini_api_key_4: str | None = None
    gemini_api_key_5: str | None = None
    rag_top_k: int | None = Field(None, ge=1, le=20)
    rag_min_score: float | None = Field(None, ge=0.0, le=1.0)
    chunk_size: int | None = Field(None, ge=200, le=8000)
    chunk_overlap: int | None = Field(None, ge=0, le=2000)
    google_drive_root_folder_id: str | None = None
    drive_sync_enabled: bool | None = None
    drive_sync_interval_minutes: int | None = Field(None, ge=5, le=24 * 60)
    google_chat_audience_url: str | None = None
    google_chat_service_account_email: str | None = None
    google_chat_skip_verify: bool | None = None


def _serializer() -> URLSafeTimedSerializer:
    secret = settings.settings_session_secret or settings.settings_admin_password
    return URLSafeTimedSerializer(secret, salt="rag-settings-auth")


def _issue_token() -> str:
    return _serializer().dumps({"role": "admin"})


def _valid_token(token: str | None) -> bool:
    if not token:
        return False
    try:
        data = _serializer().loads(token, max_age=SESSION_MAX_AGE)
        return data.get("role") == "admin"
    except (BadSignature, SignatureExpired, TypeError, ValueError):
        return False


def require_settings_auth(request: Request) -> None:
    token = request.cookies.get(COOKIE_NAME)
    if not _valid_token(token):
        raise HTTPException(status_code=401, detail="설정 로그인이 필요합니다.")


@router.post("/login")
def settings_login(body: LoginBody, response: Response):
    if body.password != settings.settings_admin_password:
        raise HTTPException(status_code=401, detail="비밀번호가 올바르지 않습니다.")
    response.set_cookie(
        key=COOKIE_NAME,
        value=_issue_token(),
        httponly=True,
        samesite="lax",
        max_age=SESSION_MAX_AGE,
        path="/",
    )
    return {"status": "ok"}


@router.post("/logout")
def settings_logout(response: Response):
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"status": "ok"}


@router.post("/password")
def change_admin_password(
    body: ChangePasswordBody,
    db: Session = Depends(get_db),
    _: None = Depends(require_settings_auth),
):
    """설정 화면 관리자 비밀번호 변경."""
    if body.current_password != settings.settings_admin_password:
        raise HTTPException(status_code=401, detail="현재 비밀번호가 올바르지 않습니다.")
    if body.new_password != body.new_password_confirm:
        raise HTTPException(status_code=400, detail="새 비밀번호 확인이 일치하지 않습니다.")
    if body.new_password == body.current_password:
        raise HTTPException(status_code=400, detail="새 비밀번호가 현재와 같습니다.")

    applied = upsert_settings(db, {"settings_admin_password": body.new_password})
    return {
        "status": "ok",
        "applied": applied,
        "message": "관리자 비밀번호를 변경했습니다. 다음 로그인부터 새 비밀번호를 사용하세요.",
    }


def _drive_status_payload(*, folder_id: str | None = None) -> dict[str, Any]:
    """인증·폴더 접근 상태를 설정 화면용으로 정리."""
    auth = get_auth_status()
    check_id = (folder_id or settings.google_drive_root_folder_id or "").strip()
    health = GoogleDriveService(interactive=False).health_check()

    # 저장 전 폴더 ID를 시험할 때: 인증만 통과한 뒤 해당 폴더 meta 조회
    folder_probe: dict[str, Any] | None = None
    if check_id and auth.get("authenticated"):
        try:
            drive = GoogleDriveService(interactive=False)
            meta = (
                drive.service.files()
                .get(fileId=check_id, fields="id, name, mimeType")
                .execute()
            )
            folder_probe = {
                "ok": True,
                "folder_id": meta.get("id"),
                "folder_name": meta.get("name"),
                "mime_type": meta.get("mimeType"),
            }
        except Exception as exc:  # noqa: BLE001
            folder_probe = {
                "ok": False,
                "folder_id": check_id,
                "detail": str(exc),
            }

    guidance = _drive_guidance(auth=auth, health=health, folder_probe=folder_probe)
    cred_path = settings.google_drive_credentials_path
    token_path = settings.google_drive_token_path
    return {
        "status": "ok" if auth.get("authenticated") and (folder_probe or {}).get("ok", health.get("status") == "ok") else "degraded",
        "auth": auth,
        "health": health,
        "folder_probe": folder_probe,
        "configured_folder_id": settings.google_drive_root_folder_id,
        "files": {
            "credentials_path": str(cred_path),
            "credentials_present": bool(auth.get("credentials_present")),
            "token_path": str(token_path),
            "token_present": bool(auth.get("token_present")),
        },
        "auth_command": (
            "$env:GOOGLE_DRIVE_CREDENTIALS_PATH=\"secrets/google/credentials.json\"; "
            "$env:GOOGLE_DRIVE_TOKEN_PATH=\"secrets/google/token.json\"; "
            "python backend/scripts/google_drive_auth.py"
        ),
        "guidance": guidance,
        "reauth_hint": (
            "폴더 ID만 바꾸는 경우 보통 재인증은 필요 없습니다. "
            "같은 구글 계정에 새 폴더 읽기 권한이 있으면 됩니다. "
            "토큰이 없거나 만료·권한 오류면 "
            "secrets/google/credentials.json 이 있는지 확인한 뒤 "
            "호스트에서 재인증 명령을 실행하세요."
        ),
    }


def _drive_guidance(
    *,
    auth: dict[str, Any],
    health: dict[str, Any],
    folder_probe: dict[str, Any] | None,
) -> str:
    if not auth.get("credentials_present"):
        return (
            "OAuth 클라이언트 파일(credentials.json)이 없습니다. "
            "secrets/google/credentials.json 을 배치한 뒤 재인증하세요."
        )
    if not auth.get("token_present"):
        return (
            "로그인 토큰(token.json)이 없습니다. "
            "PC에서 google_drive_auth.py 스크립트로 구글 로그인을 한 번 실행하세요."
        )
    if not auth.get("authenticated"):
        return (
            "토큰이 만료되었거나 유효하지 않습니다. "
            "아래 「인증 토큰 초기화」 후 호스트에서 재인증하세요."
        )
    if folder_probe is not None and not folder_probe.get("ok"):
        return (
            "폴더는 설정됐지만 접근에 실패했습니다. "
            "폴더 ID가 맞는지, 인증한 구글 계정에 공유(보기) 권한이 있는지 확인하세요. "
            "계정을 바꿔야 하면 토큰을 초기화하고 재인증하세요."
        )
    if health.get("status") == "ok" or (folder_probe and folder_probe.get("ok")):
        name = (folder_probe or {}).get("folder_name") or health.get("root_folder_name") or ""
        return f"연결 정상입니다.{(' 폴더: ' + name) if name else ''}"
    return health.get("detail") or "드라이브 상태를 확인하세요."


@router.get("/drive")
def settings_drive_status(
    folder_id: str | None = Query(None, description="시험할 폴더 ID(미저장 값)"),
    _: None = Depends(require_settings_auth),
):
    return _drive_status_payload(folder_id=folder_id)


@router.post("/drive/check")
def settings_drive_check(
    folder_id: str | None = Query(None, description="시험할 폴더 ID(미저장 값)"),
    _: None = Depends(require_settings_auth),
):
    """입력 중인 폴더 ID로 연결·접근을 다시 확인합니다."""
    return _drive_status_payload(folder_id=folder_id)


@router.post("/drive/clear-token")
def settings_drive_clear_token(_: None = Depends(require_settings_auth)):
    """OAuth 토큰 삭제 → 다음 동기화 전 호스트 재인증 필요."""
    removed = clear_token_file()
    return {
        "status": "ok",
        "removed": removed,
        "message": (
            "인증 토큰을 지웠습니다. 호스트에서 "
            "`python backend/scripts/google_drive_auth.py` 를 실행해 다시 로그인하세요."
            if removed
            else "지울 토큰 파일이 없었습니다. 이미 없거나 경로를 확인하세요."
        ),
        **_drive_status_payload(),
    }


@router.get("/session")
def settings_session(request: Request):
    ok = _valid_token(request.cookies.get(COOKIE_NAME))
    return {"status": "ok", "authenticated": ok}


@router.get("/brand")
def settings_brand(db: Session = Depends(get_db)):
    """로그인 없이 채팅 화면용 공개 정보."""
    from app.services.scope_summary import build_search_scope

    name = (settings.app_display_name or "").strip() or "회사문서 AI"
    scope = build_search_scope(db)
    return {
        "status": "ok",
        "app_display_name": name,
        "search_scope": scope,
    }


@router.get("")
def get_settings(
    request: Request,
    _: None = Depends(require_settings_auth),
):
    payload = public_settings_payload()
    return {
        "status": "ok",
        **payload,
        "scheduler": get_scheduler_status(),
    }


@router.put("")
def put_settings(
    body: SettingsUpdateBody,
    db: Session = Depends(get_db),
    _: None = Depends(require_settings_auth),
):
    updates: dict[str, Any] = {
        key: value
        for key, value in body.model_dump(exclude_unset=True).items()
        if key in EDITABLE_SPEC and value is not None
    }
    # 빈 API 키 문자열은 무시 (__CLEAR__ 는 삭제)
    for key in (
        "gemini_api_key",
        "gemini_api_key_2",
        "gemini_api_key_3",
        "gemini_api_key_4",
        "gemini_api_key_5",
    ):
        if updates.get(key, None) == "":
            updates.pop(key, None)

    applied = upsert_settings(db, updates)
    if any(
        key in applied
        for key in ("drive_sync_enabled", "drive_sync_interval_minutes")
    ):
        reschedule_scheduler(run_immediately=False)

    return {
        "status": "ok",
        "applied": applied,
        **public_settings_payload(),
        "scheduler": get_scheduler_status(),
    }
