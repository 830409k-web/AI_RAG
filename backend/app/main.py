from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.api.routes import (
    documents,
    drive,
    google_chat,
    health,
    qa,
    scheduler,
    search,
    settings as settings_routes,
)
from app.db.migrate import run_migrations
from app.db.session import SessionLocal, engine
from app.services.drive_scheduler import start_scheduler, stop_scheduler
from app.services.settings_store import apply_overrides, load_overrides_from_db

STATIC_DIR = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    with engine.connect() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        conn.commit()
    run_migrations()
    db = SessionLocal()
    try:
        apply_overrides(load_overrides_from_db(db))
    finally:
        db.close()
    start_scheduler()
    try:
        yield
    finally:
        stop_scheduler()


app = FastAPI(
    title="Company AI RAG API",
    description="사내 문서 Q&A + Drive 자동 동기화 + 설정",
    version="0.9.0",
    lifespan=lifespan,
)

app.include_router(health.router)
app.include_router(drive.router)
app.include_router(documents.router)
app.include_router(search.router)
app.include_router(qa.router)
app.include_router(google_chat.router)
app.include_router(scheduler.router)
app.include_router(settings_routes.router)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


_NO_CACHE = {
    "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
    "Pragma": "no-cache",
}


@app.get("/")
def home():
    return FileResponse(STATIC_DIR / "index.html", headers=_NO_CACHE)


@app.get("/settings")
def settings_page():
    return FileResponse(STATIC_DIR / "settings.html", headers=_NO_CACHE)


@app.get("/design/chat-popup")
def design_chat_popup():
    """작은 창(420×720) UI 디자인 목업 — API 미연동."""
    return FileResponse(STATIC_DIR / "design" / "chat-popup.html", headers=_NO_CACHE)
