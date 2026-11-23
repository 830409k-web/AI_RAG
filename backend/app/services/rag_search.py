from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.db.models.document import Document, DocumentStatus
from app.db.models.document_chunk import DocumentChunk
from app.integrations.gemini.embeddings import GeminiEmbeddingClient

# 벡터 후보를 넉넉히 가져온 뒤 가점·문서분산으로 재정렬
_CANDIDATE_MULTIPLIER = 10
_CANDIDATE_MIN = 40
_MAX_PER_DOCUMENT = 2


@dataclass
class SearchHit:
    chunk_id: int
    document_id: int
    title: str
    content: str
    score: float
    page_number: int | None
    section_title: str | None
    chunk_index: int
    drive_category: str | None
    drive_relative_path: str | None
    source_url: str | None = None

    def to_dict(self) -> dict:
        return {
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "title": self.title,
            "content": self.content,
            "score": round(self.score, 6),
            "page_number": self.page_number,
            "section_title": self.section_title,
            "chunk_index": self.chunk_index,
            "drive_category": self.drive_category,
            "drive_relative_path": self.drive_relative_path,
            "source_url": self.source_url,
        }


@dataclass
class SearchResult:
    query: str
    top_k: int
    hits: list[SearchHit]

    def to_dict(self) -> dict:
        return {
            "query": self.query,
            "top_k": self.top_k,
            "count": len(self.hits),
            "hits": [h.to_dict() for h in self.hits],
        }


def search_documents(
    db: Session,
    *,
    query: str,
    top_k: int = 5,
    document_id: int | None = None,
    min_score: float | None = None,
) -> SearchResult:
    embedder = GeminiEmbeddingClient()
    query_vec = embedder.embed_query(text=query)

    distance = DocumentChunk.embedding.cosine_distance(query_vec)
    score_expr = (1 - distance).label("score")
    candidate_n = max(_CANDIDATE_MIN, top_k * _CANDIDATE_MULTIPLIER)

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
            score_expr,
        )
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(DocumentChunk.embedding.is_not(None))
        .where(Document.status == DocumentStatus.ACTIVE.value)
        .order_by(distance)
        .limit(candidate_n)
    )
    if document_id is not None:
        stmt = stmt.where(DocumentChunk.document_id == document_id)

    rows = list(db.execute(stmt).all())

    # 제목/본문 키워드로 놓친 문서를 추가로 끌어옴
    if document_id is None:
        rows.extend(_keyword_extra_rows(db, query=query, exclude_ids={r.id for r in rows}))

    scored: list[tuple[float, SearchHit]] = []
    for row in rows:
        vector_score = float(row.score) if hasattr(row, "score") and row.score is not None else 0.45
        boost = _relevance_boost(
            query=query,
            title=row.title or "",
            path=row.drive_relative_path or "",
            content=row.content or "",
        )
        final = vector_score + boost
        if min_score is not None and vector_score < min_score and boost < 0.08:
            # 벡터가 너무 낮고 키워드 가점도 약하면 제외
            continue
        scored.append(
            (
                final,
                SearchHit(
                    chunk_id=row.id,
                    document_id=row.document_id,
                    title=row.title,
                    content=row.content,
                    score=final,
                    page_number=row.page_number,
                    section_title=row.section_title,
                    chunk_index=row.chunk_index,
                    drive_category=row.drive_category,
                    drive_relative_path=row.drive_relative_path,
                    source_url=getattr(row, "source_url", None),
                ),
            )
        )

    scored.sort(key=lambda x: x[0], reverse=True)
    hits = _diversify_hits([h for _, h in scored], top_k=top_k)

    return SearchResult(query=query, top_k=top_k, hits=hits)


def _diversify_hits(hits: list[SearchHit], *, top_k: int) -> list[SearchHit]:
    """같은 문서가 결과를 독점하지 않도록 문서당 개수를 제한."""
    per_doc: dict[int, int] = {}
    selected: list[SearchHit] = []
    leftover: list[SearchHit] = []

    for hit in hits:
        count = per_doc.get(hit.document_id, 0)
        if count < _MAX_PER_DOCUMENT:
            selected.append(hit)
            per_doc[hit.document_id] = count + 1
            if len(selected) >= top_k:
                return selected
        else:
            leftover.append(hit)

    for hit in leftover:
        if len(selected) >= top_k:
            break
        selected.append(hit)
    return selected


def _keyword_extra_rows(db: Session, *, query: str, exclude_ids: set[int]):
    """제목·경로에 핵심 단어가 있는 청크를 후보에 추가."""
    tokens = _query_tokens(query)
    if not tokens:
        return []

    # 경조/결혼/휴가 류는 제목 매칭이 중요
    title_terms: list[str] = []
    for t in tokens:
        if len(t) >= 2:
            title_terms.append(t)
    if any(t in query for t in ("결혼", "결혼식", "경조")):
        title_terms.extend(["경조", "경조휴가"])
    if "휴가" in query and "경조" not in title_terms:
        title_terms.append("경조휴가")

    # 중복 제거
    seen: set[str] = set()
    uniq_terms: list[str] = []
    for t in title_terms:
        if t not in seen:
            seen.add(t)
            uniq_terms.append(t)
    if not uniq_terms:
        return []

    conditions = []
    for term in uniq_terms[:8]:
        pattern = f"%{term}%"
        conditions.append(Document.title.ilike(pattern))
        conditions.append(Document.drive_relative_path.ilike(pattern))
        conditions.append(DocumentChunk.content.ilike(pattern))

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
        .where(DocumentChunk.embedding.is_not(None))
        .where(Document.status == DocumentStatus.ACTIVE.value)
        .where(or_(*conditions))
        .limit(30)
    )
    rows = []
    for row in db.execute(stmt).all():
        if row.id in exclude_ids:
            continue
        rows.append(_RowWithScore(row, score=0.50))
    return rows


class _RowWithScore:
    def __init__(self, row, *, score: float):
        self.id = row.id
        self.document_id = row.document_id
        self.content = row.content
        self.page_number = row.page_number
        self.section_title = row.section_title
        self.chunk_index = row.chunk_index
        self.title = row.title
        self.drive_category = row.drive_category
        self.drive_relative_path = row.drive_relative_path
        self.source_url = getattr(row, "source_url", None)
        self.score = score


_STOP_TOKENS = {
    "관련", "해서", "알려", "줘", "주세요", "대해", "대한", "무엇", "뭔가",
    "있나", "있나요", "좀", "인가요", "어때", "어떤", "내용", "것", "좀요",
}


def _query_tokens(query: str) -> list[str]:
    parts = re.split(r"[\s,./?!~\-·|]+", query.strip())
    tokens: list[str] = []
    for p in parts:
        p = p.strip()
        if len(p) >= 2 and p not in _STOP_TOKENS:
            tokens.append(p)
    for key in (
        "결혼식", "결혼", "경조휴가", "경조", "휴가", "취업규칙", "정관",
        "급여", "퇴직", "워크샵", "워크숍", "workshop",
    ):
        if key in query and key not in tokens:
            tokens.append(key)
    return tokens


def _relevance_boost(*, query: str, title: str, path: str, content: str) -> float:
    q = query.lower()
    title_l = title.lower()
    path_l = path.lower().replace("\\", "/")
    content_l = content.lower()
    content_compact = re.sub(r"\s+", "", content_l)
    boost = 0.0

    # 회사/폴더 힌트
    company_boost = _company_path_boost(q, path_l)
    boost += company_boost

    tokens = _query_tokens(query)
    for token in tokens:
        t = token.lower()
        if len(t) < 2:
            continue
        if t in title_l:
            # 제목에 핵심어가 그대로 있으면 강하게 가점 (공지 HTML 우선)
            boost += 0.18 if len(t) >= 3 else 0.08
        if t in path_l:
            boost += 0.04
        if t in content_l or t in content_compact:
            boost += 0.025

    # 행사/공지성 질문이면 공지·안내 문서를 규정 문서보다 우선
    eventish = any(k in q for k in ("워크샵", "워크숍", "행사", "일정", "공지", "안내"))
    if eventish:
        if any(k in title_l for k in ("공지", "안내", "워크샵", "워크숍")):
            boost += 0.2
        if "규정" in title_l and not any(k in title_l for k in ("워크샵", "워크숍", "행사")):
            boost -= 0.08

    # 세부 규정·기준표 문서가 질문 주제와 제목이 겹치면 가점
    topic_keys = [t for t in tokens if len(t) >= 2]
    title_hits = sum(1 for t in topic_keys if t.lower() in title_l)
    if (
        not eventish
        and title_hits >= 1
        and any(x in title_l for x in ("규정", "기준", "지침", "요령"))
    ):
        boost += 0.06 * min(title_hits, 3)
    if "취업규칙" in title_l and ("별표" in content_l or "별표" in content_compact):
        if not any(t.lower() in content_compact for t in topic_keys if len(t) >= 3):
            boost -= 0.04

    return boost


def _company_path_boost(query: str, path: str) -> float:
    """질문의 회사명과 Drive 경로가 맞으면 가점."""
    rules = [
        (("삼라희망재단", "희망재단"), ("삼라희망재단",)),
        (("sm상선", "상선"), ("상선",)),
        (("에스엠스틸", "sm스틸", "스틸"), ("스틸",)),
        (("코니스",), ("코니스",)),
        (("삼라",), ("03. 삼라", "/삼라/")),
    ]
    for aliases, path_needles in rules:
        if not any(a in query for a in aliases):
            continue
        # 삼라는 희망재단과 구분
        if "삼라" in aliases and "희망" not in "".join(aliases):
            if "희망재단" in path:
                continue
        if any(n in path for n in path_needles):
            return 0.09
    return 0.0
