# Database Schema

SQLite (`backend/data/altius.sqlite3` by default, via `DATABASE_URL`).
Defined in `backend/app/models.py` (SQLAlchemy ORM), created by
`init_db()` in `backend/app/db.py` on every backend startup — idempotent
via `Base.metadata.create_all()`, so no migration tool is used at this
scale.

There is currently **one table**: `documents`. One row per document ever
downloaded by the crawler (see [ARCHITECTURE_CRAWLER.md](ARCHITECTURE_CRAWLER.md)
for how a row gets here, via `backend/app/sync.py`).

## `documents`

| Column                     | Type                     | Nullable | Notes                                                                 |
|-----------------------------|--------------------------|----------|------------------------------------------------------------------------|
| `id`                        | INTEGER                  | no       | Primary key, autoincrement.                                            |
| `url`                       | STRING                   | no       | Portal URL the file was fetched from. **Unique.**                      |
| `source_page_url`           | STRING                   | no       | Page the link was discovered on (for traceability).                    |
| `local_path`                | STRING                   | no       | Absolute path under `downloads_dir` where the bytes were saved.        |
| `content_hash`              | STRING                   | no       | SHA-256 of the file bytes. **Unique.**                                 |
| `size_bytes`                | INTEGER                  | no       | File size in bytes.                                                     |
| `downloaded_at`             | DATETIME (tz-aware)      | no       | When the crawler fetched it.                                            |
| `classification_label`      | STRING                   | **yes**  | `"capital_account_statement"` / `"report"` / `"other"`. NULL means classification itself failed (bad/unreadable PDF, API error) — see `classification_reasoning` for why; that's different from a confident `"other"`. |
| `classification_confidence` | FLOAT                    | **yes**  | Claude's stated confidence (0–1) in `classification_label`, from `classifier/service.py`. NULL whenever `classification_label` is NULL or the file was non-PDF (no content-based confidence was possible). |
| `classification_reasoning`  | STRING                   | **yes**  | On success: Claude's one-sentence rationale for the label. On failure: a human-readable explanation ("Not classified: PDF extraction failed (...)", "Not classified: classifier call failed (...)", "Non-PDF file — classified as 'other' without content extraction ..."). |
| `needs_review`              | BOOLEAN                  | no       | Default `False`. Set `True` whenever a file needs a human look: confidence fell below `CLASSIFIER_LOW_CONFIDENCE_THRESHOLD` (0.6), classification failed outright (`classification_label` NULL), or the file was non-PDF (classified as `"other"` by extension only, no content check). Queryable via `GET /documents?needs_review=true`. |
| `created_at`                | DATETIME (tz-aware)      | no       | Row insert time (defaults to now, set by the ORM).                     |

### Constraints

- `UNIQUE(url)` — the same portal link can't produce two rows. This is
  what a re-sync checks against (`known_urls` loaded from this column)
  to avoid re-downloading a file it already has.
- `UNIQUE(content_hash)` — the same file bytes can't produce two rows
  even if linked from two different URLs/pages. Belt-and-suspenders
  against duplicate rows if a `url` somehow varies (query params,
  redirects) but the content is identical.

