# Commit 4cd250a — Add crawler module, chat stub endpoint, and frontend app

**Author:** Tamar Rotenberg
**Date:** 2026-07-22
**Stat:** 33 files changed, 2628 insertions(+)

## Summary

This commit introduces three previously-missing pieces of the system on top
of the FastAPI + SQLAlchemy + Playwright scaffold from the prior commit:

1. A Playwright-based crawler (`backend/app/crawler/`) that logs into the
   investor portal and pulls down linked documents.
2. A stub `/chat` endpoint on the FastAPI backend, with CORS enabled for
   local frontend development.
3. A full Vite/React frontend implementing a chat UI that talks to that
   endpoint.

It also adds `ARCHITECTURE.md` and `REFERENCES.md`, documenting the design
decisions behind the crawler and the overall system.

## Backend: crawler module

New package `backend/app/crawler/`, split into single-responsibility pieces:

- **`fetcher.py` — `PortalFetcher`**
  Owns one Chromium browser/context/page for the life of a crawl session via
  an async context manager. Handles login (`login()`), navigation (`goto()`),
  and exposes `.page` (for DOM reads) and `.request_context` (for raw file
  fetches) to the rest of the pipeline. Login success is judged by the
  password field disappearing from the DOM, not by URL, since the portal is
  a Material-UI SPA that may not change the URL on login.

- **`frontier.py` — `Frontier`**
  A BFS URL queue scoped to a single host. Handles dedup (via URL
  normalization — stripping fragments/trailing slashes), same-domain
  scoping, max-depth bounding, and a per-host politeness delay
  (`wait_for_turn()`) between requests. Deliberately simple/in-process:
  this crawls one authenticated portal, not the open web, so no distributed
  queue or priority frontier is needed.

- **`parser.py`**
  Extracts navigation links and document links from a rendered page via a
  single DOM round-trip (`eval_on_selector_all` over `a[href]`). Since the
  portal's internal structure is unknown ahead of time, extraction avoids
  app-specific selectors — it classifies every anchor as a nav link, a
  document link (by file extension or `download` attribute), or neither, and
  sanitizes suggested filenames for safe disk storage.

- **`downloader.py` — `DocumentDownloader`**
  Fetches document bytes through the authenticated request context, hashes
  the content (SHA-256) to dedup within a run, and writes files to
  `downloads_dir`, resolving filename collisions by appending a hash suffix.
  Disk-only — no DB or manifest writes at this stage.

- **`models.py`**
  Plain dataclasses shared across the pipeline: `CrawlTarget`,
  `DiscoveredDocument`, `DownloadedDocument`, `CrawlSummary`.

- **`service.py` — `run_crawl()`**
  Orchestrates the above: validates portal credentials are configured, logs
  in, then loops the frontier (bounded by `crawler_max_pages`/
  `crawler_max_depth`) — visiting each page, extracting nav links and
  documents, downloading documents, and accumulating a `CrawlSummary`.
  Entirely read-only against the portal (only interaction is login).

- **`__main__.py`**
  CLI entry point: `python -m backend.app.crawler` runs a crawl and prints
  the resulting `CrawlSummary` as JSON.

- **`config.py`**
  Adds four new settings: `crawler_max_depth` (3), `crawler_max_pages`
  (200), `crawler_request_delay_seconds` (1.0), `crawler_headless` (True).

## Backend: chat stub + CORS

`main.py` adds:
- `CORSMiddleware` allowing `http://localhost:5173` (the Vite dev server),
  so the frontend can call the backend during local development.
- `POST /chat`, backed by `ChatRequest`/`ChatResponse`/`ChatMessage` Pydantic
  models. The handler is a pure stub — it echoes the input message back
  (`"This is a stub response. You asked: {message}"`) with no RAG, no LLM
  call, and no persistence. Its purpose is to give the frontend a fixed
  contract to build against before the real chat pipeline exists.

## Frontend: chat UI

New Vite + React + TypeScript app under `frontend/`:

- **`api.ts`** — typed `sendChatMessage()` helper posting to
  `http://localhost:8000/chat`, matching the backend contract exactly
  (`{message, history}` → `{answer}`).
- **`types.ts`** — `Message` type (`id`, `role: 'user' | 'assistant'`,
  `content`).
- **`components/ChatPanel.tsx`** — top-level container: holds message state,
  builds the `history` array (excluding the in-flight message) on each send,
  calls the API, and appends either the assistant's reply or a friendly
  error message if the request fails.
- **`components/MessageList.tsx`** — renders the conversation, auto-scrolls
  to the newest message, and shows a hint when empty.
- **`components/MessageInput.tsx`** — text input + send button, submits on
  Enter, disabled while a request is in flight.
- **`App.tsx`** / **`main.tsx`** — standard Vite bootstrap rendering
  `<ChatPanel />`.
- Supporting scaffold: `index.html`, `vite.config.ts`, `tsconfig*.json`,
  `package.json`/`package-lock.json`, `.oxlintrc.json`, `.gitignore`, CSS
  (`App.css`, `index.css`), and static assets (`favicon.svg`, `icons.svg`).

## Docs added

- `ARCHITECTURE.md` — design rationale for the crawler and system layout.
- `REFERENCES.md` — supporting references.

(The following commit, `cb09afb`, added `ARCHITECTURE_APP.md`,
`ARCHITECTURE_CRAWLER.md`, and `SCHEMA.md` alongside these, without removing
them.)

## What this commit deliberately leaves out

- No documents are persisted to a database — the crawler writes to disk
  only.
- No real chat/RAG logic — `/chat` is a fixed-contract echo stub.
- No classification of downloaded documents.

These gaps were addressed in the next commit (`cb09afb` — classifier, chat
retrieval pipeline, and sync logic).
