# Crawler Architecture

Scope: `backend/app/crawler/`. Read-only crawl of a single authenticated
portal — logs in once, then BFS-walks same-host pages up to
`crawler_max_depth`/`crawler_max_pages`, discovering and downloading
documents to disk. This package has no DB dependency and makes no writes
itself — cross-run idempotency is achieved by the caller (`backend/app/sync.py`,
see [ARCHITECTURE_APP.md](ARCHITECTURE_APP.md)) passing in `known_urls`
(loaded from the DB) to skip and an `on_downloaded` callback to persist each
new file as it lands. Pattern follows the frontier/dedup/politeness
breakdown in [REFERENCES.md](REFERENCES.md#building-the-crawler).

```mermaid
flowchart TD
    subgraph External["External"]
        Portal[("Investor Portal (Material-UI SPA)")]
    end

    subgraph Config["Config"]
        Settings["Settings (.env)\nportal creds, max_depth, max_pages,\nrequest_delay_seconds, headless"]
    end

    subgraph Caller["Caller (backend/app/sync.py)"]
        KnownUrls["known_urls: set[str]\n(loaded from DB)"]
        OnDownloaded["on_downloaded(doc, downloaded)\nclassify + persist callback"]
    end

    subgraph Crawler["Crawler (backend/app/crawler)"]
        Service["service.run_crawl(known_urls, on_downloaded)\norchestrates the BFS loop"]
        Frontier["Frontier\nBFS queue, same-host scope,\nURL dedup, politeness delay"]
        Fetcher["PortalFetcher\nPlaywright Chromium: login + goto()"]
        Parser["parser\nextract_navigation_links()\nextract_documents()"]
        Downloader["DocumentDownloader\nfetch bytes, sha256 dedup,\nwrite to disk, raises DownloadError"]
        Models["models\nCrawlTarget / DiscoveredDocument /\nDownloadedDocument / CrawlSummary"]
    end

    subgraph Storage["Storage"]
        Downloads[("downloads_dir: raw files")]
    end

    Settings --> Service
    KnownUrls --> Service
    Service --> Models
    Service -->|"pop() next target"| Frontier
    Service -->|"goto(url)"| Fetcher

    Fetcher -->|"login()"| Portal
    Fetcher -->|"goto(url)"| Portal
    Fetcher -->|".page (rendered DOM)"| Parser
    Fetcher -->|".request_context (raw bytes)"| Downloader

    Parser -->|"nav links → add_links()"| Frontier
    Parser -->|"discovered documents"| Service
    Service -->|"doc.url in known_urls? skip : download(doc)"| Downloader
    Downloader -->|"GET file bytes"| Portal
    Downloader --> Downloads
    Service -->|"new file downloaded"| OnDownloaded
```

## Notes

- **Single host, single process.** `Frontier` scopes to the seed URL's
  host and holds the whole queue in memory — no distributed frontier,
  since this crawls one authenticated portal rather than the open web.
- **Politeness.** `Frontier.wait_for_turn()` enforces
  `crawler_request_delay_seconds` between requests to the portal host.
- **Dedup happens three times, for different reasons:** `Frontier` dedupes
  *URLs* (via `normalize_url`) so the same page isn't queued twice;
  `known_urls` (passed in by the caller, sourced from the DB) skips
  *documents already downloaded in a prior sync* before they're even
  fetched — this is what makes re-running the crawler cheap against the
  live portal instead of re-downloading the whole corpus every time;
  `DocumentDownloader` additionally dedupes *bytes* (via sha256) within
  the current run, so the same file linked from multiple pages isn't
  saved twice even if it arrived at two different URLs (which
  `known_urls` alone wouldn't catch).
- **Bounded.** The loop in `service.run_crawl()` stops when the
  frontier empties or `pages_visited` hits `crawler_max_pages`, and
  `Frontier.add()` refuses links past `crawler_max_depth` — a
  misconfigured seed can't run away.
- **Login is the only mutation.** Everything else is GET/read: nav
  links and document links are read off the DOM, files are fetched
  read-only via `request_context`, and nothing is clicked/submitted
  beyond the login form.
- **Output.** A `CrawlSummary` (pages visited, documents
  discovered/downloaded/skipped-as-duplicate/skipped-as-known/failed,
  errors) plus the downloaded files on disk. This package still makes no
  DB writes itself; `sync.py`'s `on_downloaded` callback persists each
  new file to the DB as it's downloaded (see ARCHITECTURE_APP.md).
- **Failed downloads are distinguished from benign skips.**
  `DocumentDownloader.download()` raises `DownloadError` on a non-2xx
  response (session expired mid-crawl, file removed, etc.) instead of
  returning `None` the way a duplicate does — `service.py` catches it,
  increments `documents_failed`, and appends to `errors`, so a
  mid-crawl failure reads distinctly from a clean "everything was
  already downloaded" run.
- **Logging via the stdlib `logging` module, not print().** `service.py`,
  `fetcher.py`, and `downloader.py` each get a module-level logger
  (`logging.getLogger(__name__)`); `__main__.py` calls
  `logging.basicConfig(...)` once so running the script (`python -m
  backend.app.crawler`) prints timestamped, leveled lines to stdout.
  Reason: `CrawlSummary` only reports final counts and error strings —
  it doesn't show *when* things happened or *where* in a long crawl a
  failure occurred. Since a portal login can fail, a page can 404, or a
  file download can error mid-run, and those failures need to be
  **visible, not silently swallowed** (per the assignment's honest-failure
  requirement), each stage logs its own outcome as it happens: login
  attempt/success/failure, every page visited (depth + running count
  against `max_pages`), documents found per page, and every download's
  result (saved path, duplicate skip, or failed HTTP status). This also
  makes a long-running crawl debuggable live (`tail`-able output) instead
  of only knowing what happened after the process exits.
