from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import text

from app.api.routes import drive, health
from app.db.migrate import run_migrations
from app.db.session import engine


@asynccontextmanager
async def lifespan(app: FastAPI):
    with engine.connect() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        conn.commit()
    run_migrations()
    yield


app = FastAPI(
    title="Company AI RAG API",
    description="Phase 2-2: Google Drive 문서 연동",
    version="0.3.0",
    lifespan=lifespan,
)

app.include_router(health.router)
app.include_router(drive.router)
