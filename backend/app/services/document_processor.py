from __future__ import annotations

import hashlib
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.config import settings
from app.db.models.document import Document, DocumentSourceType, DocumentStatus
from app.db.models.document_chunk import DocumentChunk
from app.integrations.gemini.embeddings import GeminiEmbeddingClient
from app.integrations.google_drive.google_drive_service import GoogleDriveService
from app.services.chunker import chunk_pages
from app.services.document_extractor import DocumentExtractError, extract_document_pages


@dataclass
class ProcessResult:
    processed: int
    skipped: int
    failed: int
    total_chunks: int
    details: list[dict]

    def to_dict(self) -> dict:
        return {
            "processed": self.processed,
            "skipped": self.skipped,
            "failed": self.failed,
            "total_chunks": self.total_chunks,
            "details": self.details,
        }


def process_documents(
    db: Session,
    *,
    force: bool = False,
    document_id: int | None = None,
) -> ProcessResult:
    query = db.query(Document).filter(
        Document.source_type == DocumentSourceType.GOOGLE_DRIVE.value,
        Document.status.in_(
            [DocumentStatus.ACTIVE.value, DocumentStatus.ERROR.value]
        ),
    )
    if document_id is not None:
        query = query.filter(Document.id == document_id)

    documents = query.order_by(Document.id.asc()).all()
    if not documents:
        return ProcessResult(0, 0, 0, 0, [])

    drive = GoogleDriveService(interactive=False)
    embedder = GeminiEmbeddingClient()

    processed = 0
    skipped = 0
    failed = 0
    total_chunks = 0
    details: list[dict] = []

    for doc in documents:
        try:
            outcome = _process_one(db, drive, embedder, doc, force=force)
            details.append(outcome)
            if outcome["status"] == "processed":
                processed += 1
                total_chunks += int(outcome.get("chunks", 0))
            elif outcome["status"] == "skipped":
                skipped += 1
            else:
                failed += 1
        except Exception as exc:
            failed += 1
            doc.status = DocumentStatus.ERROR.value
            details.append(
                {
                    "document_id": doc.id,
                    "title": doc.title,
                    "status": "failed",
                    "detail": str(exc),
                }
            )

    db.commit()
    return ProcessResult(processed, skipped, failed, total_chunks, details)


def _process_one(
    db: Session,
    drive: GoogleDriveService,
    embedder: GeminiEmbeddingClient,
    doc: Document,
    *,
    force: bool,
) -> dict:
    existing_chunk_count = (
        db.query(DocumentChunk).filter(DocumentChunk.document_id == doc.id).count()
    )
    # 이미 임베딩된 문서는 다운로드/OCR 없이 건너뜀
    # (Drive에서 바뀌면 sync가 content_hash를 비워 재처리 대상으로 만듦)
    if not force and doc.content_hash and existing_chunk_count > 0:
        return {
            "document_id": doc.id,
            "title": doc.title,
            "status": "skipped",
            "reason": "unchanged",
            "chunks": existing_chunk_count,
        }

    local_path, local_mime = drive.download_file(doc.source_file_id, doc.title)
    try:
        pages = extract_document_pages(
            local_path,
            mime_type=local_mime or doc.mime_type,
            file_name=doc.title,
        )
    except DocumentExtractError as exc:
        raise ValueError(str(exc)) from exc
    if not pages:
        raise ValueError("파일에서 추출된 텍스트가 없습니다.")

    full_text = "\n\n".join(page.text for page in pages)
    content_hash = hashlib.sha256(full_text.encode("utf-8")).hexdigest()

    chunks = chunk_pages(
        pages,
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
        default_section_title=doc.drive_category,
    )
    if not chunks:
        raise ValueError("청크가 생성되지 않았습니다.")

    db.query(DocumentChunk).filter(DocumentChunk.document_id == doc.id).delete()

    for chunk in chunks:
        embedding = embedder.embed_document(text=chunk.content, title=doc.title)
        db.add(
            DocumentChunk(
                document_id=doc.id,
                chunk_index=chunk.chunk_index,
                content=chunk.content,
                embedding=embedding,
                token_count=chunk.token_count,
                section_title=chunk.section_title,
                page_number=chunk.page_number,
                metadata_={
                    **chunk.metadata,
                    "company_category": doc.drive_category,
                    "relative_path": doc.drive_relative_path,
                    "source_file_id": doc.source_file_id,
                },
            )
        )

    doc.content_hash = content_hash
    doc.status = DocumentStatus.ACTIVE.value
    db.flush()

    return {
        "document_id": doc.id,
        "title": doc.title,
        "status": "processed",
        "chunks": len(chunks),
        "content_hash": content_hash,
    }


__all__ = ["ProcessResult", "process_documents"]
