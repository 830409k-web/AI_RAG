from __future__ import annotations

import re
from dataclasses import dataclass

from app.services.pdf_extractor import PageText

SECTION_PATTERN = re.compile(r"(제\s*\d+\s*조[^\n]{0,40})")


@dataclass
class TextChunk:
    chunk_index: int
    content: str
    page_number: int | None
    section_title: str | None
    token_count: int | None
    metadata: dict


def chunk_pages(
    pages: list[PageText],
    *,
    chunk_size: int,
    chunk_overlap: int,
    default_section_title: str | None = None,
) -> list[TextChunk]:
    if chunk_size <= 0:
        raise ValueError("chunk_size must be > 0")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be >= 0 and < chunk_size")

    units: list[tuple[str, int, str | None]] = []
    for page in pages:
        section = _detect_section(page.text) or default_section_title
        units.append((page.text, page.page_number, section))

    if not units:
        return []

    chunks: list[TextChunk] = []
    buffer = ""
    buffer_page: int | None = None
    buffer_section: str | None = None

    def flush() -> None:
        nonlocal buffer, buffer_page, buffer_section
        content = buffer.strip()
        if not content:
            buffer = ""
            return
        chunks.append(
            TextChunk(
                chunk_index=len(chunks),
                content=content,
                page_number=buffer_page,
                section_title=buffer_section,
                token_count=_estimate_tokens(content),
                metadata={
                    "page_number": buffer_page,
                    "section_title": buffer_section,
                },
            )
        )
        if chunk_overlap > 0 and len(content) > chunk_overlap:
            buffer = content[-chunk_overlap:]
        else:
            buffer = ""

    for text, page_number, section in units:
        if not buffer:
            buffer_page = page_number
            buffer_section = section
        elif buffer_page is None:
            buffer_page = page_number

        remaining = text
        while remaining:
            space_left = chunk_size - len(buffer)
            if space_left <= 0:
                flush()
                buffer_page = page_number
                buffer_section = section or buffer_section
                continue

            take = remaining[:space_left]
            buffer += (("\n" if buffer and not buffer.endswith("\n") else "") + take)
            remaining = remaining[space_left:]
            if len(buffer) >= chunk_size:
                flush()
                buffer_page = page_number
                buffer_section = section or buffer_section

    if buffer.strip():
        flush()

    return chunks


def _detect_section(text: str) -> str | None:
    match = SECTION_PATTERN.search(text)
    if not match:
        return None
    return re.sub(r"\s+", " ", match.group(1)).strip()


def _estimate_tokens(text: str) -> int:
    # 한글/영문 혼합 문서용 대략치 (정확한 tokenizer 대신)
    return max(1, len(text))
