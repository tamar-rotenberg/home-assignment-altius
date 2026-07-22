"""Bridges the (disk-only) crawler and the database.

This is what makes sync idempotent end-to-end: before crawling, it loads
every URL already recorded in the DB and passes that set into `run_crawl`
so known files aren't re-fetched from the portal; as each *new* file is
downloaded, it's classified and persisted as a single `Document` row
immediately (not batched at the end) so a crash mid-crawl doesn't lose
already-downloaded/classified progress or cause it to be re-fetched next
run. `content_hash`/`url` unique constraints on `Document` are the last
line of defense against duplicate rows. Classification failures (bad PDF,
API error) don't block the insert — they're recorded on the row itself
(`needs_review=True`, `classification_reasoning` explains why) so they stay
visible instead of silently dropping the file or guessing a label.

The `SyncState`/`start_sync`/`get_status` section below is the thin API-
facing layer on top of `run_sync`: an in-memory (not DB-persisted — this
process's lifetime is all it needs to cover) tracker that a `POST /sync`
endpoint updates and a `GET /sync/status` endpoint polls, so the frontend
can show live progress + a final success/failure without websockets.
"""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Callable, Literal

from sqlalchemy.exc import IntegrityError

from backend.app.classifier import classify_file
from backend.app.crawler.models import CrawlSummary, DiscoveredDocument, DownloadedDocument
from backend.app.crawler.service import run_crawl
from backend.app.db import SessionLocal, init_db
from backend.app.models import Document

logger = logging.getLogger(__name__)


async def run_sync(on_progress: Callable[[CrawlSummary], None] | None = None) -> CrawlSummary:
    init_db()
    db = SessionLocal()
    try:
        known_urls = {url for (url,) in db.query(Document.url).all()}
        logger.info("Loaded %d known document URL(s) from DB", len(known_urls))

        def persist(doc: DiscoveredDocument, downloaded: DownloadedDocument) -> None:
            result = classify_file(downloaded.local_path, doc.suggested_filename)

            db.add(
                Document(
                    url=downloaded.url,
                    source_page_url=doc.source_page_url,
                    local_path=downloaded.local_path,
                    content_hash=downloaded.content_hash,
                    size_bytes=downloaded.size_bytes,
                    downloaded_at=downloaded.downloaded_at,
                    classification_label=result.label,
                    classification_confidence=result.confidence,
                    classification_reasoning=result.reasoning,
                    needs_review=result.needs_review,
                )
            )
            try:
                db.commit()
            except IntegrityError:
                # Same url/content_hash already recorded (e.g. two links to
                # identical bytes across pages within this run) — not a
                # failure, just nothing new to store.
                db.rollback()
                logger.info("Document already recorded, skipping insert: %s", downloaded.url)
                return

            if result.needs_review:
                logger.warning("Needs review: %s (%s)", downloaded.url, result.reasoning)

        return await run_crawl(known_urls=known_urls, on_downloaded=persist, on_progress=on_progress)
    finally:
        db.close()


SyncPhase = Literal["idle", "running", "success", "failed"]


@dataclass
class SyncState:
    status: SyncPhase = "idle"
    phase: str = ""
    started_at: datetime | None = None
    finished_at: datetime | None = None
    pages_visited: int = 0
    documents_discovered: int = 0
    documents_downloaded: int = 0
    documents_skipped: int = 0
    documents_failed: int = 0
    error: str | None = None


class SyncAlreadyRunningError(Exception):
    """Raised by `start_sync` when a sync is already in flight."""


# Module-level singleton: a single-process dev server with no auth/multi-
# tenant concerns (per the assignment's own scope guardrails), so there's
# exactly one "current sync" to track — no DB row needed for it.
_state = SyncState()
_task: asyncio.Task[None] | None = None


def _apply_progress(summary: CrawlSummary) -> None:
    _state.pages_visited = summary.pages_visited
    _state.documents_discovered = summary.documents_discovered
    _state.documents_downloaded = summary.documents_downloaded
    _state.documents_skipped = (
        summary.documents_skipped_duplicate + summary.documents_skipped_known + summary.documents_no_file
    )
    _state.documents_failed = summary.documents_failed
    _state.phase = f"crawling — page {summary.pages_visited}, {summary.documents_downloaded} downloaded"


async def _execute() -> None:
    try:
        summary = await run_sync(on_progress=_apply_progress)
        _apply_progress(summary)
        _state.status = "failed" if summary.errors else "success"
        _state.error = "; ".join(summary.errors) or None
    except Exception as exc:
        # Anything that escapes run_sync entirely (not just a per-document
        # failure, which run_sync already captures in summary.errors) must
        # still flip status away from "running" — otherwise a crash leaves
        # /sync/status stuck showing "running" forever with no way to retry.
        logger.exception("Sync crashed")
        _state.status = "failed"
        _state.error = str(exc)
    finally:
        _state.finished_at = datetime.now(timezone.utc)


async def start_sync() -> SyncState:
    global _task
    if _task is not None and not _task.done():
        raise SyncAlreadyRunningError("A sync is already running")

    _state.status = "running"
    _state.phase = "logging in"
    _state.started_at = datetime.now(timezone.utc)
    _state.finished_at = None
    _state.pages_visited = 0
    _state.documents_discovered = 0
    _state.documents_downloaded = 0
    _state.documents_skipped = 0
    _state.documents_failed = 0
    _state.error = None

    _task = asyncio.create_task(_execute())
    return _state


def get_status() -> SyncState:
    return _state


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    summary = asyncio.run(run_sync())
    print(json.dumps(asdict(summary), indent=2, default=str))


if __name__ == "__main__":
    main()
