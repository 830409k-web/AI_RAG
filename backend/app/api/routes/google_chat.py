from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.integrations.gemini.chat import GeminiChatError
from app.integrations.gemini.embeddings import GeminiEmbeddingError
from app.integrations.google_chat.events import (
    build_chat_response,
    extract_user_text,
    is_added_to_space,
    is_addon_event,
)
from app.integrations.google_chat.verify import verify_google_chat_request
from app.services.rag_qa import answer_question

router = APIRouter(tags=["google-chat"])

_WELCOME = (
    "안녕하세요. 회사 문서(정관 등) AI 도우미입니다.\n"
    "예: SM상선 1주 금액은?, 삼라 정관 목적 조항 알려줘"
)


@router.post("/google-chat")
async def google_chat_webhook(
    request: Request,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    if not verify_google_chat_request(authorization):
        raise HTTPException(status_code=401, detail="Unauthorized Google Chat request")

    try:
        event: dict[str, Any] = await request.json()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail="Invalid JSON body") from exc

    addon = is_addon_event(event)

    if is_added_to_space(event):
        return build_chat_response(text=_WELCOME, as_addon=addon)

    # 단순 핑/헬스
    if event.get("type") == "CARD_CLICKED":
        return build_chat_response(text="지원하지 않는 동작입니다.", as_addon=addon)

    question = extract_user_text(event)
    if not question:
        # Google이 연결 확인할 때 빈 이벤트가 올 수 있음
        return build_chat_response(text=_WELCOME, as_addon=addon)

    try:
        result = answer_question(db, query=question)
        return build_chat_response(text=result.to_chat_text(), as_addon=addon)
    except (GeminiChatError, GeminiEmbeddingError) as exc:
        return build_chat_response(
            text=f"일시적으로 답변을 만들지 못했습니다.\n{exc}",
            as_addon=addon,
        )
    except Exception as exc:  # noqa: BLE001
        return build_chat_response(
            text=f"처리 중 오류가 발생했습니다.\n{exc}",
            as_addon=addon,
        )
