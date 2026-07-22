from fastapi import FastAPI

from backend.app.config import settings

app = FastAPI(title="Altius Investor Portal")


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
