from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="MAPBP_",
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "R6-MAPBP API"
    environment: str = "development"
    debug: bool = False
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'data' / 'mapbp.db').as_posix()}"
    jwt_secret: str = "local-alpha-change-me-this-is-not-production"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 480
    cors_origins: str = (
        "http://127.0.0.1:4173,http://127.0.0.1:4174,"
        "http://127.0.0.1:4175,http://localhost:4173,"
        "http://localhost:4174,http://localhost:4175"
    )
    seed_demo_data: bool = True
    auto_create_schema: bool = True
    artifacts_dir: Path = BACKEND_DIR / "artifacts"

    # External providers are optional. Empty credentials keep the corresponding
    # adapter disabled; R6TV ZIP imports never make outbound requests.
    liquipedia_mode: str = "manual_only"
    liquipedia_api_url: str = ""
    liquipedia_api_key: str = ""
    r6tv_mode: str = "manual_csv_zip"
    r6tv_api_url: str = ""
    r6tv_api_key: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def liquipedia_configured(self) -> bool:
        return bool(self.liquipedia_api_url and self.liquipedia_api_key)

    @property
    def r6tv_api_configured(self) -> bool:
        return bool(self.r6tv_api_url and self.r6tv_api_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()
