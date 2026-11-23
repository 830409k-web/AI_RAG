from __future__ import annotations

from google import genai
from google.genai import types

from app.config import settings
from app.integrations.gemini.keys import (
    call_with_api_key_failover,
    gemini_keys_configured_count,
    list_gemini_api_keys,
)


class GeminiEmbeddingError(Exception):
    pass


class GeminiEmbeddingClient:
    def __init__(self) -> None:
        if not list_gemini_api_keys():
            raise GeminiEmbeddingError(
                "구글 AI 비밀번호(API 키)가 없습니다. 설정 화면 또는 .env에 넣어 주세요."
            )

    def embed_document(self, *, text: str, title: str | None = None) -> list[float]:
        payload = _prepare_document(text, title)
        return self._embed(contents=payload)

    def embed_query(self, *, text: str) -> list[float]:
        query = text.strip()
        if not query:
            raise GeminiEmbeddingError("검색어가 비어 있습니다.")
        return self._embed(contents=_prepare_document(query, title="query"))

    def _embed(self, *, contents: str) -> list[float]:
        def _once(api_key: str) -> list[float]:
            client = genai.Client(api_key=api_key)
            result = client.models.embed_content(
                model=settings.embedding_model,
                contents=contents,
                config=types.EmbedContentConfig(
                    output_dimensionality=settings.embedding_dimension,
                ),
            )
            if not result.embeddings:
                raise GeminiEmbeddingError("임베딩 결과가 비어 있습니다.")
            values = list(result.embeddings[0].values or [])
            if len(values) != settings.embedding_dimension:
                raise GeminiEmbeddingError(
                    f"임베딩 차원 불일치: expected={settings.embedding_dimension}, got={len(values)}"
                )
            return values

        try:
            return call_with_api_key_failover("embed", _once, retries_per_key=2)
        except GeminiEmbeddingError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise GeminiEmbeddingError(f"임베딩 실패: {exc}") from exc

    def health_check(self) -> dict:
        try:
            vector = self.embed_document(text="health check", title="none")
            return {
                "status": "ok",
                "configured": True,
                "api_key_count": gemini_keys_configured_count(),
                "model": settings.embedding_model,
                "dimension": len(vector),
            }
        except Exception as exc:
            return {
                "status": "error",
                "configured": gemini_keys_configured_count() > 0,
                "api_key_count": gemini_keys_configured_count(),
                "model": settings.embedding_model,
                "dimension": settings.embedding_dimension,
                "detail": str(exc),
            }


def _prepare_document(content: str, title: str | None) -> str:
    safe_title = title.strip() if title and title.strip() else "none"
    return f"title: {safe_title} | text: {content}"
