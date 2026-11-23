from __future__ import annotations

import json
import logging
import re
from pathlib import PurePosixPath

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models.document import Document, DocumentStatus
from app.db.models.document_chunk import DocumentChunk
from app.integrations.gemini.chat import GeminiChatClient, GeminiChatError
from app.services.rag_search import SearchHit, search_documents

logger = logging.getLogger(__name__)

_DEFER_PATTERN = re.compile(
    r"별표|첨부\s*[0-9一二三四五六七八九]|첨부\s*[12]\.?|"
    r"세부\s*기준|세부\s*규정|별도\s*규정|에\s*의한다|에\s*따른다|"
    r"지급기준|휴가\s*기준",
    re.IGNORECASE,
)

_QUOTED_NAME = re.compile(r"[「\"“‘']([^」\"”’']{2,40})[」\"”’']")
_ATTACH_NAME = re.compile(
    r"(?:첨부\s*[0-9.]+\s*[)）]?\s*|“|\"|「)([^”\"」\n]{2,40}?)(?:”|\"|」|에\s*의)",
    re.IGNORECASE,
)

_REWRITE_SYSTEM = """당신은 회사 문서 검색 도우미입니다.
사용자 질문을 문서 검색에 유리한 짧은 검색어 2~4개로만 바꿉니다.
규칙:
- 원문에 있는 핵심 명사(예: 워크샵, 경조휴가, 삼라)는 반드시 유지
- '워크샵/워크숍'과 'Google Workspace(워크스페이스)'를 혼동하지 말 것
- 행사·공지·일정 질문이면 규정 문서보다 공지/안내 검색어를 우선
- 일상 표현을 규정/표 용어로 풀어 쓸 수 있음 (예: 결혼식 휴가 → 경조휴가 본인결혼)
- JSON만 출력: {"queries":["검색어1","검색어2"]}
"""


def retrieve_for_question(
    db: Session,
    *,
    query: str,
    top_k: int | None = None,
) -> list[SearchHit]:
    """원문 검색 우선 + 질문 확장 → '별표/첨부' 미룸 시 추가 검색 → 병합."""
    k = top_k or settings.rag_top_k
    original = query.strip()
    search_queries = _expand_queries(original)

    merged: dict[int, SearchHit] = {}
    pinned: list[SearchHit] = []

    for index, sq in enumerate(search_queries):
        result = search_documents(
            db,
            query=sq,
            top_k=max(k, 6),
            min_score=settings.rag_min_score,
        )
        for hit in result.hits:
            # 원문 질문 검색 결과는 우선 가점 (확장 검색이 규정을 덮어쓰지 않게)
            adjusted = hit
            if index == 0:
                adjusted = SearchHit(
                    chunk_id=hit.chunk_id,
                    document_id=hit.document_id,
                    title=hit.title,
                    content=hit.content,
                    score=hit.score + 0.22,
                    page_number=hit.page_number,
                    section_title=hit.section_title,
                    chunk_index=hit.chunk_index,
                    drive_category=hit.drive_category,
                    drive_relative_path=hit.drive_relative_path,
                    source_url=hit.source_url,
                )
                if len(pinned) < min(3, k):
                    pinned.append(adjusted)
            _keep_best(merged, adjusted)

    hits = sorted(merged.values(), key=lambda h: h.score, reverse=True)

    if hits and _looks_deferred(hits):
        followups = _followup_queries(original, hits)
        folder_hits = _same_folder_keyword_hits(db, hits=hits, query=original, limit=12)
        for hit in folder_hits:
            _keep_best(merged, hit)

        for fq in followups:
            result = search_documents(
                db,
                query=fq,
                top_k=max(k, 6),
                min_score=max(0.25, settings.rag_min_score - 0.05),
            )
            for hit in result.hits:
                bumped = SearchHit(
                    chunk_id=hit.chunk_id,
                    document_id=hit.document_id,
                    title=hit.title,
                    content=hit.content,
                    score=hit.score + 0.04,
                    page_number=hit.page_number,
                    section_title=hit.section_title,
                    chunk_index=hit.chunk_index,
                    drive_category=hit.drive_category,
                    drive_relative_path=hit.drive_relative_path,
                    source_url=hit.source_url,
                )
                _keep_best(merged, bumped)

        hits = sorted(merged.values(), key=lambda h: h.score, reverse=True)

    return _diversify(_merge_pinned(pinned, hits), top_k=k)


def _expand_queries(query: str) -> list[str]:
    queries = [query.strip()]
    try:
        chat = GeminiChatClient()
        raw = chat.generate(
            system=_REWRITE_SYSTEM,
            user=f"원문 질문: {query.strip()}",
        )
        parsed = _parse_queries_json(raw)
        for item in parsed:
            if item and item not in queries:
                queries.append(item)
    except (GeminiChatError, Exception) as exc:  # noqa: BLE001
        logger.warning("query rewrite skip: %s", exc)

    # 실패해도 원문 + 간단 보조어는 유지
    if len(queries) == 1:
        compact = re.sub(r"\s+", " ", query).strip()
        if compact not in queries:
            queries.append(compact)
    return queries[:4]


def _parse_queries_json(raw: str) -> list[str]:
    text = raw.strip()
    if "```" in text:
        text = re.sub(r"```(?:json)?", "", text).replace("```", "").strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if not match:
            return []
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError:
            return []
    items = data.get("queries") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return []
    out: list[str] = []
    for item in items:
        s = str(item).strip()
        if 1 < len(s) <= 80:
            out.append(s)
    return out


def _looks_deferred(hits: list[SearchHit]) -> bool:
    """상위 결과가 '별표/첨부 참조' 위주이고 기준표가 없으면 True."""
    has_defer = False
    has_concrete = False
    for hit in hits[:8]:
        text = hit.content or ""
        if _DEFER_PATTERN.search(text):
            has_defer = True
        if _has_concrete_detail(text):
            has_concrete = True
    return has_defer and not has_concrete


def _has_concrete_detail(text: str) -> bool:
    """기준표·일수표처럼 '실제로 쓸 숫자'가 보이는지."""
    compact = re.sub(r"\s+", "", text)
    markers = (
        "휴가일수",
        "경조휴가기준",
        "지급기준",
        "본인결혼",
        "첨부(1",
        "첨부1.",
        "첨부(2",
        "구분",
    )
    if any(m in compact for m in markers) and re.search(
        r"\d+(영업일|만원|일)", compact
    ):
        return True
    # 표 형태로 숫자+단위가 여러 번
    if len(re.findall(r"\d+영업일|\d+만원", compact)) >= 2:
        return True
    return False


def _followup_queries(query: str, hits: list[SearchHit]) -> list[str]:
    names: list[str] = []
    for hit in hits[:6]:
        text = hit.content or ""
        for match in _QUOTED_NAME.findall(text):
            names.append(match.strip())
        for match in _ATTACH_NAME.findall(text):
            names.append(match.strip())
        # 경로의 회사 폴더 + 원문 핵심
        folder = _company_folder(hit.drive_relative_path)
        if folder:
            names.append(f"{folder} {query}")

    # 원문에서 주제 보조
    topic_bits = []
    for key in ("경조", "휴가", "결혼", "급여", "퇴직", "출장", "여비", "학자금", "채용"):
        if key in query:
            topic_bits.append(key)
    if topic_bits:
        names.append(" ".join(topic_bits) + " 규정 기준")

    cleaned: list[str] = []
    seen: set[str] = set()
    for name in names:
        n = re.sub(r"\s+", " ", name).strip(" .")
        if len(n) < 2 or n in seen:
            continue
        seen.add(n)
        cleaned.append(n)
    return cleaned[:5]


def _same_folder_keyword_hits(
    db: Session,
    *,
    hits: list[SearchHit],
    query: str,
    limit: int = 12,
) -> list[SearchHit]:
    """같은 Drive 폴더에서 제목이 질문/첨부명과 맞는 다른 문서 청크를 직접 가져옴."""
    folders = []
    for hit in hits[:5]:
        folder = _parent_folder(hit.drive_relative_path)
        if folder and folder not in folders:
            folders.append(folder)
    if not folders:
        return []

    keywords = _followup_queries(query, hits)
    keywords.extend(_query_tokens(query))
    keywords = [k for k in keywords if len(k) >= 2][:8]
    if not keywords:
        return []

    folder_conds = [Document.drive_relative_path.ilike(f"{folder}/%") for folder in folders]
    title_conds = []
    for kw in keywords:
        # 너무 긴 followup 문장은 제목 매칭에 부적합
        token = kw if len(kw) <= 20 else _query_tokens(kw)[0] if _query_tokens(kw) else kw[:12]
        title_conds.append(Document.title.ilike(f"%{token}%"))
        title_conds.append(DocumentChunk.content.ilike(f"%{token}%"))

    already = {h.document_id for h in hits}
    stmt = (
        select(
            DocumentChunk.id,
            DocumentChunk.document_id,
            DocumentChunk.content,
            DocumentChunk.page_number,
            DocumentChunk.section_title,
            DocumentChunk.chunk_index,
            Document.title,
            Document.drive_category,
            Document.drive_relative_path,
            Document.source_url,
        )
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(Document.status == DocumentStatus.ACTIVE.value)
        .where(DocumentChunk.embedding.is_not(None))
        .where(or_(*folder_conds))
        .where(or_(*title_conds))
        .limit(limit * 3)
    )
    out: list[SearchHit] = []
    for row in db.execute(stmt).all():
        # 이미 있는 문서도 구체 표 청크면 허용
        score = 0.78 if row.document_id not in already else 0.72
        if _has_concrete_detail(row.content or ""):
            score += 0.12
        out.append(
            SearchHit(
                chunk_id=row.id,
                document_id=row.document_id,
                title=row.title,
                content=row.content,
                score=score,
                page_number=row.page_number,
                section_title=row.section_title,
                chunk_index=row.chunk_index,
                drive_category=row.drive_category,
                drive_relative_path=row.drive_relative_path,
                source_url=row.source_url,
            )
        )
        if len(out) >= limit:
            break
    return out


def _keep_best(bucket: dict[int, SearchHit], hit: SearchHit) -> None:
    prev = bucket.get(hit.chunk_id)
    if prev is None or hit.score > prev.score:
        bucket[hit.chunk_id] = hit


def _merge_pinned(pinned: list[SearchHit], hits: list[SearchHit]) -> list[SearchHit]:
    """원문 검색 상위 결과를 앞에 고정하고 나머지를 이어 붙임."""
    seen: set[int] = set()
    out: list[SearchHit] = []
    for hit in pinned + hits:
        if hit.chunk_id in seen:
            continue
        seen.add(hit.chunk_id)
        out.append(hit)
    return out


def _diversify(hits: list[SearchHit], *, top_k: int, max_per_doc: int = 2) -> list[SearchHit]:
    per_doc: dict[int, int] = {}
    selected: list[SearchHit] = []
    leftover: list[SearchHit] = []
    for hit in hits:
        n = per_doc.get(hit.document_id, 0)
        if n < max_per_doc:
            selected.append(hit)
            per_doc[hit.document_id] = n + 1
            if len(selected) >= top_k:
                return selected
        else:
            leftover.append(hit)
    for hit in leftover:
        if len(selected) >= top_k:
            break
        selected.append(hit)
    return selected


def _parent_folder(path: str | None) -> str | None:
    if not path:
        return None
    normalized = path.replace("\\", "/")
    parent = str(PurePosixPath(normalized).parent)
    return parent if parent and parent != "." else None


def _company_folder(path: str | None) -> str | None:
    if not path:
        return None
    parts = path.replace("\\", "/").split("/")
    return parts[0] if parts else None


def _query_tokens(query: str) -> list[str]:
    parts = re.split(r"[\s,./?!~\-·|]+", query.strip())
    tokens = [p for p in parts if len(p) >= 2]
    for key in ("결혼식", "결혼", "경조휴가", "경조", "휴가", "급여", "퇴직", "출장"):
        if key in query and key not in tokens:
            tokens.append(key)
    return tokens
