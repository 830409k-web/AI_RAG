from __future__ import annotations

import re
from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.document import Document, DocumentStatus
from app.db.models.document_chunk import DocumentChunk

_PREFIX = re.compile(r"^\d+\.\s*")


def build_search_scope(db: Session, *, max_labels: int = 8) -> dict:
    """DB 문서 폴더를 보고 검색 가능 범위 문구를 만든다."""
    rows = db.execute(
        select(Document.drive_category, Document.drive_relative_path)
        .join(DocumentChunk, DocumentChunk.document_id == Document.id)
        .where(Document.status == DocumentStatus.ACTIVE.value)
        .distinct()
    ).all()

    labels: Counter[str] = Counter()
    for category, relative in rows:
        for label in _labels_from_path(category, relative):
            labels[label] += 1

    if not labels:
        return {
            "labels": [],
            "summary": "아직 검색할 문서가 없습니다. 드라이브 동기화 후 다시 확인해 주세요.",
            "document_folders": 0,
        }

    # 문서 수가 많은 주제 우선
    ordered = [name for name, _ in labels.most_common(max_labels)]
    joined = " · ".join(ordered)
    summary = f"지금은 {joined}을(를) 찾아 답합니다."
    # 조사 다듬기: '을(를)' → 받침 없으면 를만 쓰긴 어려우니 짧게
    summary = f"지금은 {joined} 문서를 찾아 답합니다."

    return {
        "labels": ordered,
        "summary": summary,
        "document_folders": len(labels),
    }


def _labels_from_path(category: str | None, relative: str | None) -> list[str]:
    raw = (category or "").strip()
    if not raw and relative:
        parts = relative.replace("\\", "/").split("/")
        raw = "/".join(parts[:2]) if len(parts) >= 2 else (parts[0] if parts else "")

    if not raw:
        return []

    parts = [p.strip() for p in raw.replace("\\", "/").split("/") if p.strip()]
    if not parts:
        return []

    # 1단계: 회사/영역, 2단계: 문서유형
    company = _clean_segment(parts[0])
    if len(parts) == 1:
        return [company] if company else []

    doc_type = _clean_segment(parts[1])
    if not doc_type:
        return [company] if company else []

    # 공통 폴더는 유형만 (공지사항, 인사발령)
    if "공통" in company:
        return [doc_type]

    # 정관은 "계열사 정관"으로 묶을 수도 있지만, 회사명이 있으면 "삼라 정관"
    if doc_type in {"정관"} and company:
        return [f"{company} {doc_type}"]

    # 업무규정 등
    if company:
        return [f"{company} {doc_type}"]
    return [doc_type]


def _clean_segment(value: str) -> str:
    text = _PREFIX.sub("", value.strip())
    # 괄호·대괄호 장식 제거
    text = re.sub(r"^\[|\]$", "", text).strip()
    aliases = {
        "공지사항": "공지",
        "전사공지": "공지",
        "업무규정": "업무규정",
        "인사발령": "인사발령",
    }
    if text in aliases:
        text = aliases[text]
    if text.startswith("전사공지") or text.startswith("공지"):
        if "공지" in text:
            text = "공지"
    # 너무 긴 세그먼트는 앞부분만
    if len(text) > 24:
        text = text[:24].rstrip()
    return text
