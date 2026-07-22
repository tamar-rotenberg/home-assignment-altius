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


settings = Settings()
