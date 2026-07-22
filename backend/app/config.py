from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    portal_base_url: str = ""
    portal_username: str = ""
    portal_password: str = ""

    anthropic_api_key: str = ""

    database_url: str = "sqlite:///./backend/data/altius.sqlite3"
    downloads_dir: str = "./backend/downloads"

    classifier_low_confidence_threshold: float = 0.6
    classifier_model: str = "claude-haiku-4-5-20251001"

    # Chat synthesizes/cites across multiple retrieved excerpts rather than
    # picking one label off a short excerpt, so it gets a stronger model
    # than the classifier.
    chat_model: str = "claude-sonnet-5"

    crawler_max_depth: int = 3
    crawler_max_pages: int = 200
    crawler_request_delay_seconds: float = 1.0
    crawler_headless: bool = True


settings = Settings()
