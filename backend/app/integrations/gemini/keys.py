from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import TypeVar

from app.config import settings

logger = logging.getLogger(__name__)

T = TypeVar("T")

KEY_ATTRS = (
    "gemini_api_key",
    "gemini_api_key_2",
    "gemini_api_key_3",
    "gemini_api_key_4",
    "gemini_api_key_5",
)

CLEAR_SENTINEL = "__CLEAR__"

# 다음 키로 넘길 만한 일시/할당량 오류 신호
_RETRY_HINTS = (
    "429",
    "503",
    "500",
    "502",
    "504",
    "resource_exhausted",
    "unavailable",
    "quota",
    "rate limit",
    "rate_limit",
    "too many requests",
    "timeout",
    "timed out",
    "temporarily",
    "overloaded",
    "connection",
    "ssl",
    "deadline",
)


def list_gemini_api_keys() -> list[str]:
    """비어 있지 않은 API 키를 1→5 순서로 반환 (중복 제거)."""
    keys: list[str] = []
    for attr in KEY_ATTRS:
        value = str(getattr(settings, attr, "") or "").strip()
        if value and value not in keys:
            keys.append(value)
    return keys


def gemini_keys_configured_count() -> int:
    return len(list_gemini_api_keys())


def is_retryable_gemini_error(exc: BaseException) -> bool:
    message = str(exc).lower()
    return any(hint in message for hint in _RETRY_HINTS)


def call_with_api_key_failover(
    operation: str,
    fn: Callable[[str], T],
    *,
    retries_per_key: int = 1,
    pause_seconds: float = 1.5,
) -> T:
    """키 순서대로 호출. 일시 오류면 같은 키 재시도 후 다음 키로 넘김."""
    keys = list_gemini_api_keys()
    if not keys:
        raise RuntimeError(
            "구글 AI 비밀번호(API 키)가 없습니다. 설정 화면 또는 .env에 넣어 주세요."
        )

    last_error: BaseException | None = None
    for index, api_key in enumerate(keys, start=1):
        for attempt in range(1, retries_per_key + 1):
            try:
                result = fn(api_key)
                if index > 1 or attempt > 1:
                    logger.info(
                        "Gemini %s 성공: 키#%s (시도 %s)",
                        operation,
                        index,
                        attempt,
                    )
                return result
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                retryable = is_retryable_gemini_error(exc)
                logger.warning(
                    "Gemini %s 실패: 키#%s 시도%s/%s retryable=%s err=%s",
                    operation,
                    index,
                    attempt,
                    retries_per_key,
                    retryable,
                    exc,
                )
                if not retryable:
                    # 잘못된 키·권한 등은 다음 키로 한 번 더 시도
                    if index < len(keys):
                        break
                    raise
                if attempt < retries_per_key:
                    time.sleep(pause_seconds * attempt)
                    continue
                # 같은 키 소진 → 다음 키
                break

    assert last_error is not None
    raise last_error
