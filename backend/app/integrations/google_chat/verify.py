from __future__ import annotations

from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

from app.config import settings


def verify_google_chat_request(authorization: str | None) -> bool:
    """Google Chat/Add-on 요청의 Bearer ID 토큰을 검증합니다.

    GOOGLE_CHAT_SKIP_VERIFY=true 이면 로컬 테스트용으로 통과시킵니다.
    서비스 계정/엔드포인트가 비어 있으면 검증을 건너뜁니다(초기 설정 단계).
    """
    if settings.google_chat_skip_verify:
        return True

    audience = (settings.google_chat_audience_url or "").strip()
    email = (settings.google_chat_service_account_email or "").strip()
    if not audience or not email:
        # 아직 Chat 앱 설정 전이면 개발 편의상 통과
        return True

    if not authorization or not authorization.startswith("Bearer "):
        return False

    token = authorization[len("Bearer ") :].strip()
    if not token:
        return False

    try:
        payload = id_token.verify_oauth2_token(
            token,
            google_requests.Request(),
            audience,
        )
        return payload.get("email") == email
    except Exception:  # noqa: BLE001
        return False
