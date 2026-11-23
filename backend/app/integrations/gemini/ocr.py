from __future__ import annotations

import re
import shutil
import tempfile
import time
import uuid
from pathlib import Path

from google import genai

from app.config import settings
from app.integrations.gemini.keys import call_with_api_key_failover, list_gemini_api_keys
from app.services.pdf_extractor import PageText


class GeminiOcrError(Exception):
    pass


_PAGE_SPLIT = re.compile(r"===PAGE\s+(\d+)===", re.IGNORECASE)


def extract_pdf_pages_with_gemini(path: str) -> list[PageText]:
    if not list_gemini_api_keys():
        raise GeminiOcrError("구글 AI 비밀번호(API 키)가 없습니다.")

    source = Path(path)

    def _once(api_key: str) -> list[PageText]:
        return _extract_with_client(api_key=api_key, source=source)

    try:
        return call_with_api_key_failover(
            "ocr",
            _once,
            retries_per_key=1,
            pause_seconds=2.0,
        )
    except GeminiOcrError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise GeminiOcrError(f"Gemini OCR 실패: {exc}") from exc


def _extract_with_client(*, api_key: str, source: Path) -> list[PageText]:
    client = genai.Client(api_key=api_key)

    # google-genai 업로드 경로가 ASCII만 허용하는 경우가 있어 임시 파일로 복사
    temp_path = Path(tempfile.gettempdir()) / f"rag_ocr_{uuid.uuid4().hex}.pdf"
    shutil.copy2(source, temp_path)
    try:
        uploaded = client.files.upload(file=str(temp_path))
    finally:
        temp_path.unlink(missing_ok=True)

    for _ in range(60):
        meta = client.files.get(name=uploaded.name)
        state = getattr(meta, "state", None)
        state_name = getattr(state, "name", str(state))
        if state_name == "ACTIVE":
            break
        if state_name == "FAILED":
            raise GeminiOcrError("Gemini 파일 업로드 처리 실패")
        time.sleep(1)
    else:
        raise GeminiOcrError("Gemini 파일 업로드 대기 시간 초과")

    prompt = (
        "이 PDF의 모든 페이지 텍스트를 빠짐없이 추출하세요. "
        "한국어 문서입니다. 표와 조항 번호도 유지하세요. "
        "각 페이지는 반드시 아래 형식으로 구분하세요.\n"
        "===PAGE 1===\n"
        "(1페이지 텍스트)\n"
        "===PAGE 2===\n"
        "(2페이지 텍스트)\n"
        "텍스트가 없는 페이지도 ===PAGE n=== 헤더는 남기세요."
    )

    models = _ocr_model_candidates()
    last_error: Exception | None = None
    text = ""

    for model in models:
        for attempt in range(4):
            try:
                result = client.models.generate_content(
                    model=model,
                    contents=[uploaded, prompt],
                )
                text = (result.text or "").strip()
                if text:
                    last_error = None
                    break
                last_error = GeminiOcrError(f"{model}: OCR 결과가 비어 있습니다.")
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                message = str(exc)
                if "404" in message or "NOT_FOUND" in message:
                    break
                time.sleep(4 * (attempt + 1))
                continue
        if text:
            break

    if not text:
        raise GeminiOcrError(f"Gemini OCR 실패: {last_error}")

    pages = _parse_pages(text)
    if not pages:
        pages = [PageText(page_number=1, text=text)]
    return pages


def _ocr_model_candidates() -> list[str]:
    primary = settings.gemini_ocr_model
    fallbacks = [
        "gemini-3.8-flash",
        "gemini-3.7-flash",
        "gemini-3.6-flash",
        "gemini-3.5-flash",
        "gemini-3.1-flash-lite",
    ]
    ordered: list[str] = []
    for model in [primary, *fallbacks]:
        if model and model not in ordered:
            ordered.append(model)
    return ordered


def _parse_pages(text: str) -> list[PageText]:
    matches = list(_PAGE_SPLIT.finditer(text))
    if not matches:
        return []

    pages: list[PageText] = []
    for index, match in enumerate(matches):
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        page_number = int(match.group(1))
        if body:
            pages.append(PageText(page_number=page_number, text=body))
    return pages
