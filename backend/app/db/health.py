from sqlalchemy import text
from sqlalchemy.orm import Session


def check_postgresql_connection(db: Session) -> bool:
    result = db.execute(text("SELECT 1")).scalar_one()
    return result == 1


def check_pgvector_extension(db: Session) -> bool:
    row = db.execute(
        text("SELECT 1 FROM pg_extension WHERE extname = 'vector' LIMIT 1")
    ).first()
    return row is not None


def run_pgvector_smoke_test(db: Session) -> dict:
    """벡터 타입과 거리 연산이 동작하는지 최소 검증."""
    distance = db.execute(
        text("SELECT '[1,2,3]'::vector <=> '[1,2,4]'::vector AS distance")
    ).scalar_one()
    return {"distance_sample": float(distance), "ok": True}
