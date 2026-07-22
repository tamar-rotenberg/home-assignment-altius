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

    crawler_max_depth: int = 3
    crawler_max_pages: int = 200
    crawler_request_delay_seconds: float = 1.0
    crawler_headless: bool = True


settings = Settings()
