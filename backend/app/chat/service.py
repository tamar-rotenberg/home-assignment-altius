"""Grounded chat: retrieve report excerpts, then force Claude to answer only
from what was retrieved and to cite exactly which excerpts it used.

The citations tool schema's `citations` field is a JSON-schema enum built
fresh per request from the ids of the excerpts actually retrieved for that
question — Claude can only ever emit an id that was in the prompt, so a
fabricated source (a file the model didn't actually see) isn't just
instructed against, it's structurally impossible.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from anthropic import Anthropic
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.chat.chunking import Chunk, build_chunks
from backend.app.chat.retrieval import TfidfIndex
from backend.app.config import settings
from backend.app.models import Document

logger = logging.getLogger(__name__)

TOP_K = 12
# Cosine-similarity floor below which we treat a question as out-of-corpus
# and skip the LLM call entirely, rather than handing Claude a handful of
# barely-related excerpts and hoping it declines to use them.
MIN_RELEVANCE = 0.05

NOT_COVERED_ANSWER = (
    "I couldn't find anything in the synced reports about that. It may be out of the "
    "corpus we've downloaded, or worth re-syncing if it should be there."
)

SYSTEM_PROMPT = """You answer questions about a private-equity fund for its investors, using \
ONLY the report excerpts provided below — never outside knowledge. Each excerpt is labeled with \
an id, its source filename, and its reporting period (which may be "unknown").

Rules:
- Cite every claim by mentioning the filename and reporting period inline in the prose, e.g. \
"(Q3_2023_Report.pdf, Q3 2023)".
- Synthesize across excerpts/quarters when the question calls for it (e.g. "how did X evolve").
- Only list an excerpt id in `citations` if you actually used it to compose the answer.
- If the excerpts don't actually answer the question, set grounded=false and say so plainly in \
`answer` instead of guessing or filling in with outside knowledge."""

ANSWER_TOOL_NAME = "answer_question"


@dataclass
class Citation:
    filename: str
    reporting_period: str | None
    source_page_url: str


@dataclass
class ChatAnswer:
    answer: str
    citations: list[Citation]
    grounded: bool


# Module-level, process-lifetime cache: rebuilding means re-reading and
# re-chunking every report PDF, so it's keyed off (id, content_hash) of the
# current "report" rows and only rebuilt when that set actually changes
# (e.g. a sync added a new report).
_index_cache: tuple[frozenset[tuple[int, str]], TfidfIndex] | None = None


def _load_index(db: Session) -> TfidfIndex:
    global _index_cache

    reports = list(db.scalars(select(Document).where(Document.classification_label == "report")))
    cache_key = frozenset((doc.id, doc.content_hash) for doc in reports)

    if _index_cache is not None and _index_cache[0] == cache_key:
        return _index_cache[1]

    chunks = build_chunks(reports)
    index = TfidfIndex(chunks)
    _index_cache = (cache_key, index)
    logger.info("Chat index rebuilt: %d report(s), %d chunk(s)", len(reports), len(chunks))
    return index


def _format_context(chunks: list[Chunk]) -> str:
    blocks = [
        f"[{chunk.id}] Source: {chunk.filename} — {chunk.reporting_period or 'unknown'} — "
        f"page {chunk.page_number}\n{chunk.text}"
        for chunk in chunks
    ]
    return "\n\n---\n\n".join(blocks)


def _build_tool(chunk_ids: list[str]) -> dict:
    return {
        "name": ANSWER_TOOL_NAME,
        "description": "Record the answer to the user's question, grounded in the provided excerpts.",
        "input_schema": {
            "type": "object",
            "properties": {
                "answer": {
                    "type": "string",
                    "description": "The prose answer, with inline citations.",
                },
                "grounded": {
                    "type": "boolean",
                    "description": "True if the excerpts contain enough information to answer.",
                },
                "citations": {
                    "type": "array",
                    "items": {"type": "string", "enum": chunk_ids},
                    "description": "Excerpt ids actually used to compose the answer.",
                },
            },
            "required": ["answer", "grounded", "citations"],
        },
    }


def answer_question(message: str, history: list[dict], db: Session) -> ChatAnswer:
    """Never raises: any failure (retrieval finds nothing, the API call errors)
    is returned as an honest, visible answer rather than a fabricated one."""
    index = _load_index(db)
    matches = index.search(message, top_k=TOP_K)
    relevant_chunks = [chunk for chunk, score in matches if score >= MIN_RELEVANCE]

    if not relevant_chunks:
        return ChatAnswer(answer=NOT_COVERED_ANSWER, citations=[], grounded=False)

    chunks_by_id = {chunk.id: chunk for chunk in relevant_chunks}

    claude_messages = [
        {"role": turn["role"], "content": turn["content"]}
        for turn in history
        if turn.get("role") in ("user", "assistant")
    ]
    claude_messages.append(
        {
            "role": "user",
            "content": f"Excerpts:\n\n{_format_context(relevant_chunks)}\n\n---\n\nQuestion: {message}",
        }
    )

    try:
        client = Anthropic(api_key=settings.anthropic_api_key)
        response = client.messages.create(
            model=settings.chat_model,
            max_tokens=1000,
            system=SYSTEM_PROMPT,
            tools=[_build_tool(list(chunks_by_id))],
            tool_choice={"type": "tool", "name": ANSWER_TOOL_NAME},
            messages=claude_messages,
        )
        tool_use = next(block for block in response.content if block.type == "tool_use")
        answer = tool_use.input["answer"]
        grounded = bool(tool_use.input["grounded"])
        cited_ids = tool_use.input.get("citations", [])
    except Exception as exc:
        logger.error("Chat call failed: %s", exc)
        return ChatAnswer(
            answer=f"Something went wrong answering from the documents ({exc}). Please try again.",
            citations=[],
            grounded=False,
        )

    seen: set[tuple[str, str | None]] = set()
    citations: list[Citation] = []
    # If the model says it couldn't ground the answer, don't surface
    # citations even if it listed some anyway — a "not covered" message with
    # sources attached would read as a contradiction.
    for chunk_id in cited_ids if grounded else []:
        chunk = chunks_by_id.get(chunk_id)
        if chunk is None:
            continue
        key = (chunk.filename, chunk.reporting_period)
        if key in seen:
            continue
        seen.add(key)
        citations.append(
            Citation(
                filename=chunk.filename,
                reporting_period=chunk.reporting_period,
                source_page_url=chunk.source_page_url,
            )
        )

    return ChatAnswer(answer=answer, citations=citations, grounded=grounded)
