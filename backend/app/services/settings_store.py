from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models.app_setting import AppSetting

logger = logging.getLogger(__name__)

# UI/API에서 편집 허용 키와 타입
EDITABLE_SPEC: dict[str, type] = {
    "app_display_name": str,
    "gemini_chat_model": str,
    "gemini_ocr_model": str,
    "gemini_api_key": str,
    "gemini_api_key_2": str,
    "gemini_api_key_3": str,
    "gemini_api_key_4": str,
    "gemini_api_key_5": str,
    "settings_admin_password": str,
    "rag_top_k": int,
    "rag_min_score": float,
    "chunk_size": int,
    "chunk_overlap": int,
    "google_drive_root_folder_id": str,
    "drive_sync_enabled": bool,
    "drive_sync_interval_minutes": int,
    "google_chat_audience_url": str,
    "google_chat_service_account_email": str,
    "google_chat_skip_verify": bool,
}

SECRET_KEYS = {
    "gemini_api_key",
    "gemini_api_key_2",
    "gemini_api_key_3",
    "gemini_api_key_4",
    "gemini_api_key_5",
    "settings_admin_password",
}


def load_overrides_from_db(db: Session) -> dict[str, str]:
    rows = db.scalars(select(AppSetting)).all()
    return {row.key: row.value for row in rows}


def apply_overrides(raw: dict[str, str]) -> list[str]:
    """DB/요청 문자열 값을 런타임 settings에 반영. 적용된 키 목록 반환."""
    applied: list[str] = []
    for key, raw_value in raw.items():
        if key not in EDITABLE_SPEC:
            continue
        try:
            value = _coerce(raw_value, EDITABLE_SPEC[key])
        except (TypeError, ValueError) as exc:
            logger.warning("settings override skip %s: %s", key, exc)
            continue
        if key == "drive_sync_interval_minutes":
            value = max(5, int(value))
        if key == "rag_top_k":
            value = max(1, min(20, int(value)))
        if key == "rag_min_score":
            value = max(0.0, min(1.0, float(value)))
        setattr(settings, key, value)
        applied.append(key)
    return applied


def upsert_settings(db: Session, updates: dict[str, Any]) -> list[str]:
    """허용 키만 DB에 저장하고 런타임 반영."""
    to_store: dict[str, str] = {}
    for key, value in updates.items():
        if key not in EDITABLE_SPEC:
            continue
        if key in SECRET_KEYS:
            text = "" if value is None else str(value).strip()
            if text == "":
                continue
            if text == "__CLEAR__":
                to_store[key] = ""
                continue
            to_store[key] = text
            continue

        coerced = _coerce(value, EDITABLE_SPEC[key])
        if key == "drive_sync_interval_minutes":
            coerced = max(5, int(coerced))
        to_store[key] = _serialize(coerced)

    if not to_store:
        return []

    for key, text_value in to_store.items():
        row = db.get(AppSetting, key)
        if row is None:
            db.add(AppSetting(key=key, value=text_value))
        else:
            row.value = text_value
    db.commit()
    return apply_overrides(to_store)


def public_settings_payload() -> dict[str, Any]:
    editable = {}
    for key in EDITABLE_SPEC:
        value = getattr(settings, key)
        if key in SECRET_KEYS:
            editable[key] = _mask_secret(str(value or ""))
            editable[f"{key}_set"] = bool(value)
        else:
            editable[key] = value

    from app.integrations.gemini.keys import gemini_keys_configured_count

    return {
        "editable": editable,
        "readonly": {
            "embedding_model": settings.embedding_model,
            "embedding_dimension": settings.embedding_dimension,
            "postgres_host": settings.postgres_host,
            "postgres_db": settings.postgres_db,
            "google_chat_webhook_path": "/google-chat",
            "gemini_api_key_count": gemini_keys_configured_count(),
        },
    }


def _coerce(value: Any, typ: type) -> Any:
    if typ is bool:
        if isinstance(value, bool):
            return value
        text = str(value).strip().lower()
        if text in {"1", "true", "yes", "on"}:
            return True
        if text in {"0", "false", "no", "off"}:
            return False
        raise ValueError(f"invalid bool: {value}")
    if typ is int:
        return int(value)
    if typ is float:
        return float(value)
    return str(value).strip()


def _serialize(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _mask_secret(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 4:
        return "****"
    return "****" + value[-4:]
