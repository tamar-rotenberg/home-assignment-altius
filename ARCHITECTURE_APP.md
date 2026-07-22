# App Architecture (excluding the crawler)

Scope: everything except `backend/app/crawler/` — the FastAPI backend,
storage, and frontend. See [ARCHITECTURE_CRAWLER.md](ARCHITECTURE_CRAWLER.md)
for how documents land on disk in the first place, and
[SCHEMA.md](SCHEMA.md) for the `documents` table. Solid arrows are
implemented today; dashed arrows are planned, per the RAG/classification
patterns in [REFERENCES.md](REFERENCES.md).

```mermaid
flowchart TD
    subgraph External["External"]
        ClaudeAPI[("Anthropic Claude API")]
        Portal[("Investor Portal")]
        UserActor(["User"])
    end

    subgraph Frontend["Frontend (React + Vite)"]
        ChatPanel["ChatPanel\nMessageList + MessageInput\n(implemented)"]
        Dashboard["Document Dashboard\n(planned)"]
        SyncButton["SyncBar\n(implemented)"]
    end

    subgraph Backend["FastAPI Backend (backend/app)"]
        API["main.py\n/health, /health/config, /chat,\n/documents, /sync, /sync/status"]
        Sync["sync.py: run_sync()\nload known_urls -> crawl -> classify -> persist\n(implemented; CLI: python -m backend.app.sync,\nor via POST /sync)"]
        Crawler["crawler.service.run_crawl()\n(see ARCHITECTURE_CRAWLER.md)"]
        DB["db.py + models.py\nDocument ORM, init_db()"]
        Extractor["classifier/extractor.py\npypdf, first 5 pages\n(implemented)"]
        Classifier["classifier/service.py\nClaude tool-use:\nlabel + confidence + reasoning\n(implemented)"]
        Retriever["Retriever\nRAG over documents (planned)"]
        ChatService["Grounded Chat Service\n(planned)"]
    end

    subgraph Storage["Storage"]
        SQLite[("SQLite: documents\nurl/hash unique, classification,\nneeds_review")]
        Downloads[("downloads_dir: raw files")]
    end

    UserActor --> ChatPanel
    UserActor -.-> Dashboard
    UserActor --> SyncButton

    ChatPanel -->|"POST /chat {message, history}"| API
    API -->|"stub echo response"| ChatPanel
    Dashboard -.->|"GET /documents (route live,\nno UI consuming it yet)"| API
    SyncButton -->|"POST /sync, GET /sync/status"| API
    API --> Sync
    API -.->|"planned"| ChatService

    Sync -->|"known_urls (dedup by URL,\nskip before fetch)"| DB
    Sync --> Crawler
    Crawler -->|"login + walk + download"| Portal
    Crawler --> Downloads
    Crawler -->|"on_downloaded(doc, downloaded)\nper new file"| Sync
    Sync --> Extractor
    Extractor --> Classifier
    Classifier -->|"classify + confidence"| ClaudeAPI
    Sync -->|"insert Document row\n(label, confidence, needs_review)"| DB
    DB --> SQLite

    ChatService -.-> Retriever
    Retriever -.-> SQLite
    ChatService -.->|"grounded answer + citations"| ClaudeAPI
```

## Notes

- **The database is implemented and wired into a working sync path.**
  `backend/app/models.py` defines `Document` (one row per downloaded
  file — url, source page, local path, content hash, size,
  `classification_*`, `needs_review`); `db.py:init_db()` creates the
  table via `Base.metadata.create_all()` (called on FastAPI startup and
  at the top of `run_sync()` — no migration tool at this scale). See
  [SCHEMA.md](SCHEMA.md) for the full column reference.
- **`sync.py` is the orchestrator that makes sync idempotent
  end-to-end.** `run_sync()`: (1) loads every `url` already in the DB,
  (2) passes that set into `crawler.service.run_crawl(known_urls=...)`
  so already-downloaded files are skipped *before* being re-fetched from
  the portal (not just deduped after the fact), (3) as each genuinely
  new file lands on disk, classifies it (`classifier.service.classify_file`)
  and inserts one `Document` row immediately — not batched at the end,
  so a crash mid-crawl doesn't lose already-downloaded/classified
  progress or cause it to be re-fetched next run. `url`/`content_hash`
  unique constraints on `Document` are the last line of defense against
  duplicate rows.
- **Classifier is implemented and wired end-to-end.**
  `classifier/extractor.py` pulls text from the first 5 pages of a PDF
  (pypdf, capped at 6000 chars — enough to identify document *type*,
  not a full-text dump); `classifier/service.py` sends filename +
  excerpt to Claude via forced tool-use for a structured `(label,
  confidence, reasoning)`. Every failure mode — non-PDF, unreadable/
  scanned PDF, API error — sets `needs_review=True` with a `reasoning`
  string explaining why, instead of guessing a label or dropping the
  file, per the assignment's honest-failure requirement. `sync.py`
  calls it synchronously per file, right before the DB insert, so a
  `Document` row is always written already-classified (or already
  flagged) in one write. Queryable via `GET /documents` /
  `GET /documents?needs_review=true`.
- **`POST /sync` + `GET /sync/status` + the frontend Sync button are
  all implemented**, closing the loop from the take-home's Frontend
  requirement: `SyncBar.tsx` (in `App.tsx`, alongside `ChatPanel`)
  triggers `POST /sync` and polls `GET /sync/status` to show live
  progress and a final success/failure, without websockets.
- **Only `/chat` is real today, and it's a stub.** `main.py` returns a
  canned echo (`This is a stub response. You asked: ...`) — no RAG, no
  Claude API call, no DB read/write. It exists to unblock the frontend
  against a fixed request/response contract
  (`ChatRequest`/`ChatResponse`).
- **Still planned (dashed above), mapping to REFERENCES.md:**
  - *Document Dashboard* — a files-list UI over `GET /documents`; the
    endpoint is live, nothing consumes it yet. Explicitly a
    nice-to-have in the take-home.
  - *Retriever* + *ChatService* — retrieve-then-generate over stored
    documents (chunking + retrieval over extracted report text, not just
    the classifier's 5-page excerpt), grounding answers with citations
    back to source file + reporting period (see the RAG + Claude
    Citations references).
- **CORS is currently locked to the Vite dev server** (`http://localhost:5173`)
  in `main.py`, so the frontend must run on that origin/port to talk to
  the API locally.
