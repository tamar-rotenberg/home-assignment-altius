from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from backend.app.config import settings

app = FastAPI(title="Altius Investor Portal")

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
    return {
        "database_url": settings.database_url,
        "downloads_dir": settings.downloads_dir,
        "portal_base_url": settings.portal_base_url,
    }


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    message: str
    history: list[ChatMessage] = []


class ChatResponse(BaseModel):
    answer: str


@app.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest) -> ChatResponse:
    """Stub chat endpoint. Returns a canned/echo response.

    No RAG, no Claude API calls, no DB persistence - just enough to unblock
    the frontend chat UI against a fixed contract.
    """
    answer = f"This is a stub response. You asked: {request.message}"
    return ChatResponse(answer=answer)
