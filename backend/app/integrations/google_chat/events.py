from __future__ import annotations

import re
from typing import Any


_MENTION = re.compile(r"<users/[^>]+>")


def extract_user_text(event: dict[str, Any]) -> str | None:
    """Chat 이벤트(구형/애드온)에서 사용자 질문 텍스트를 추출합니다."""
    # Google Workspace add-on Chat event
    chat = event.get("chat")
    if isinstance(chat, dict):
        for key in ("messagePayload", "addedToSpacePayload", "appCommandPayload"):
            payload = chat.get(key)
            if not isinstance(payload, dict):
                continue
            message = payload.get("message")
            if isinstance(message, dict):
                text = _pick_text(message)
                if text:
                    return text

    # Classic Chat interaction event
    event_type = event.get("type")
    if event_type == "MESSAGE":
        message = event.get("message") or {}
        return _pick_text(message)
    if event_type in {"ADDED_TO_SPACE", "REMOVED_FROM_SPACE"}:
        return None

    # Fallback: common shapes
    message = event.get("message")
    if isinstance(message, dict):
        return _pick_text(message)
    return None


def is_added_to_space(event: dict[str, Any]) -> bool:
    if event.get("type") == "ADDED_TO_SPACE":
        return True
    chat = event.get("chat")
    if isinstance(chat, dict) and "addedToSpacePayload" in chat:
        return True
    return False


def build_chat_response(*, text: str, as_addon: bool) -> dict[str, Any]:
    if as_addon:
        return {
            "hostAppDataAction": {
                "chatDataAction": {
                    "createMessageAction": {
                        "message": {"text": text},
                    }
                }
            }
        }
    return {"text": text}


def is_addon_event(event: dict[str, Any]) -> bool:
    return isinstance(event.get("chat"), dict) or "commonEventObject" in event


def _pick_text(message: dict[str, Any]) -> str | None:
    for key in ("argumentText", "text"):
        value = message.get(key)
        if isinstance(value, str) and value.strip():
            cleaned = _MENTION.sub("", value).strip()
            return cleaned or None
    return None
