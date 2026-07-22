from datetime import datetime

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from backend.app.chat import answer_question
from backend.app.config import settings
from backend.app.db import get_db, init_db
from backend.app.models import Document
from backend.app.sync import SyncAlreadyRunningError, SyncState, get_status, start_sync

app = FastAPI(title="Altius Investor Portal")
init_db()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/health/config")
def health_config() -> dict:
    # This route has no auth, and database_url can carry a "user:password@host"
    # credential (e.g. Postgres in prod) — hide_password keeps the endpoint
    # useful for checking connectivity without leaking that secret to anyone
    # who can reach the API.
    database_url = make_url(settings.database_url).render_as_string(hide_password=True)
    return {
        "database_url": database_url,
        "downloads_dir": settings.downloads_dir,
        "portal_base_url": settings.portal_base_url,
    }


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    url: str
    source_page_url: str
    local_path: str
    size_bytes: int
    downloaded_at: datetime
    classification_label: str | None
    classification_confidence: float | None
    classification_reasoning: str | None
    needs_review: bool


@app.get("/documents", response_model=list[DocumentOut])
def list_documents(
    needs_review: bool | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[Document]:
    """Every tracked document and its classification.

    ?needs_review=true surfaces low-confidence/failed classifications so
    they're visible via the API today, ahead of a dedicated files page
    (explicitly a nice-to-have in the assignment).
    """
    stmt = select(Document).order_by(Document.downloaded_at.desc())
    if needs_review is not None:
        stmt = stmt.where(Document.needs_review == needs_review)
    return list(db.scalars(stmt))


class SyncStatusOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    status: str
    phase: str
    started_at: datetime | None
    finished_at: datetime | None
    pages_visited: int
    documents_discovered: int
    documents_downloaded: int
    documents_skipped: int
    documents_failed: int
    error: str | None


@app.post("/sync", response_model=SyncStatusOut, status_code=202)
async def sync_now() -> SyncState:
    """Kick off a sync run in the background; poll GET /sync/status for progress.

    202 + immediate return, not a blocking call — the crawl can take a while,
    and the assignment explicitly allows polling over websockets/live push.
    """
    try:
        return await start_sync()
    except SyncAlreadyRunningError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/sync/status", response_model=SyncStatusOut)
def sync_status() -> SyncState:
    return get_status()


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    message: str
    history: list[ChatMessage] = []


class CitationOut(BaseModel):
    filename: str
    reporting_period: str | None
    source_page_url: str


class ChatResponse(BaseModel):
    answer: str
    citations: list[CitationOut]
    grounded: bool


@app.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest, db: Session = Depends(get_db)) -> ChatResponse:
    """Grounded Q&A over documents classified as `report`.

    Retrieves relevant excerpts first, then forces Claude to answer only
    from those excerpts and to cite which ones it used — see
    backend/app/chat/service.py for why fabricated citations aren't just
    discouraged but structurally prevented.
    """
    history = [message.model_dump() for message in request.history]
    result = answer_question(request.message, history, db)
    return ChatResponse(
        answer=result.answer,
        citations=[CitationOut(**vars(citation)) for citation in result.citations],
        grounded=result.grounded,
    )
