from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings


def table_exists(db: Session, table_name: str) -> bool:
    row = db.execute(
        text(
            """
            SELECT 1
            FROM information_schema.tables
            WHERE table_schema = 'public'
              AND table_name = :table_name
            LIMIT 1
            """
        ),
        {"table_name": table_name},
    ).first()
    return row is not None


def column_data_type(db: Session, table_name: str, column_name: str) -> str | None:
    return db.execute(
        text(
            """
            SELECT data_type
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = :table_name
              AND column_name = :column_name
            """
        ),
        {"table_name": table_name, "column_name": column_name},
    ).scalar_one_or_none()


def embedding_column_dimension(db: Session) -> int | None:
    """document_chunks.embedding 의 vector 차원."""
    type_label = db.execute(
        text(
            """
            SELECT format_type(a.atttypid, a.atttypmod)
            FROM pg_attribute a
            JOIN pg_class c ON a.attrelid = c.oid
            JOIN pg_namespace n ON c.relnamespace = n.oid
            WHERE n.nspname = 'public'
              AND c.relname = 'document_chunks'
              AND a.attname = 'embedding'
              AND NOT a.attisdropped
            """
        )
    ).scalar_one_or_none()
    if not type_label or not type_label.startswith("vector("):
        return None
    inner = type_label.removeprefix("vector(").removesuffix(")")
    try:
        return int(inner)
    except ValueError:
        return None


def foreign_key_documents_to_chunks(db: Session) -> bool:
    row = db.execute(
        text(
            """
            SELECT 1
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
              ON tc.constraint_name = kcu.constraint_name
             AND tc.table_schema = kcu.table_schema
            JOIN information_schema.constraint_column_usage ccu
              ON ccu.constraint_name = tc.constraint_name
             AND ccu.table_schema = tc.table_schema
            WHERE tc.constraint_type = 'FOREIGN KEY'
              AND tc.table_schema = 'public'
              AND tc.table_name = 'document_chunks'
              AND kcu.column_name = 'document_id'
              AND ccu.table_name = 'documents'
            LIMIT 1
            """
        )
    ).first()
    return row is not None


def fk_on_delete_cascade(db: Session) -> bool:
    confdeltype = db.execute(
        text(
            """
            SELECT c.confdeltype
            FROM pg_constraint c
            JOIN pg_class rel ON rel.oid = c.conrelid
            JOIN pg_namespace n ON n.oid = rel.relnamespace
            WHERE n.nspname = 'public'
              AND rel.relname = 'document_chunks'
              AND c.contype = 'f'
              AND pg_get_constraintdef(c.oid) LIKE '%document_id%'
            LIMIT 1
            """
        )
    ).scalar_one_or_none()
    # confdeltype 'c' = CASCADE
    return confdeltype == "c"


def check_rag_schema(db: Session) -> dict:
    documents_ok = table_exists(db, "documents")
    chunks_ok = table_exists(db, "document_chunks")
    metadata_ok = column_data_type(db, "document_chunks", "metadata") == "jsonb"
    embedding_dim = embedding_column_dimension(db)
    embedding_dim_ok = embedding_dim == settings.embedding_dimension
    fk_ok = foreign_key_documents_to_chunks(db) if chunks_ok else False
    cascade_ok = fk_on_delete_cascade(db) if chunks_ok else False

    all_ok = (
        documents_ok
        and chunks_ok
        and metadata_ok
        and embedding_dim_ok
        and fk_ok
        and cascade_ok
    )

    return {
        "status": "ok" if all_ok else "degraded",
        "documents_table": documents_ok,
        "document_chunks_table": chunks_ok,
        "embedding_model": settings.embedding_model,
        "embedding_dimension": settings.embedding_dimension,
        "embedding_column_dimension": embedding_dim,
        "metadata_jsonb": metadata_ok,
        "foreign_key_ok": fk_ok,
        "on_delete_cascade": cascade_ok,
    }
