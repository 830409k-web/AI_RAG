from __future__ import annotations

from google import genai

from app.config import settings
from app.integrations.gemini.keys import call_with_api_key_failover, list_gemini_api_keys


class GeminiChatError(Exception):
    pass


class GeminiChatClient:
    def __init__(self) -> None:
        if not list_gemini_api_keys():
            raise GeminiChatError(
                "구글 AI 비밀번호(API 키)가 없습니다. 설정 화면 또는 .env에 넣어 주세요."
            )
        self._model = settings.gemini_chat_model

    def generate(self, *, system: str, user: str) -> str:
        prompt = f"{system.strip()}\n\n---\n\n{user.strip()}"

        def _once(api_key: str) -> str:
            client = genai.Client(api_key=api_key)
            result = client.models.generate_content(
                model=self._model,
                contents=prompt,
            )
            text = (result.text or "").strip()
            if not text:
                raise GeminiChatError("Gemini 응답이 비어 있습니다.")
            return text

        try:
            return call_with_api_key_failover("chat", _once, retries_per_key=2)
        except GeminiChatError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise GeminiChatError(f"Gemini 응답 생성 실패: {exc}") from exc
