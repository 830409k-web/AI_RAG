from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader

try:
    import pymupdf
except ImportError:  # pragma: no cover
    pymupdf = None


@dataclass
class PageText:
    page_number: int
    text: str


def extract_pdf_pages(path: str | Path) -> list[PageText]:
    path = Path(path)
    pages = _extract_with_pymupdf(path)
    if pages:
        return pages
    return _extract_with_pypdf(path)


def extract_pdf_pages_with_fallback(path: str | Path) -> list[PageText]:
    """일반 텍스트 추출 후 실패하면 Gemini OCR로 폴백."""
    pages = extract_pdf_pages(path)
    if pages:
        return pages

    from app.integrations.gemini.ocr import extract_pdf_pages_with_gemini

    return extract_pdf_pages_with_gemini(str(path))


def _extract_with_pypdf(path: Path) -> list[PageText]:
    reader = PdfReader(str(path))
    pages: list[PageText] = []
    for index, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        cleaned = _normalize_text(text)
        if cleaned:
            pages.append(PageText(page_number=index, text=cleaned))
    return pages


def _extract_with_pymupdf(path: Path) -> list[PageText]:
    if pymupdf is None:
        return []
    doc = pymupdf.open(str(path))
    pages: list[PageText] = []
    try:
        for index, page in enumerate(doc, start=1):
            cleaned = _normalize_text(page.get_text("text") or "")
            if cleaned:
                pages.append(PageText(page_number=index, text=cleaned))
    finally:
        doc.close()
    return pages


def _normalize_text(text: str) -> str:
    lines = [line.strip() for line in text.replace("\x00", "").splitlines()]
    lines = [line for line in lines if line]
    return "\n".join(lines).strip()
