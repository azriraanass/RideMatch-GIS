from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    PROJECT_NAME: str = "RideMatch GIS"
    API_V1_PREFIX: str = "/api/v1"

    # Database (matches docker-compose.yml)
    DATABASE_URL: str = "postgresql+psycopg2://ridematch_user:changeme@localhost:5434/ridematch"

    # JWT Security
    JWT_SECRET: str
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 24 hours

    # CORS (accepts comma-separated string from Docker env or list)
    CORS_ORIGINS: list[str] | str = ["http://localhost:5173"]

    # External GIS Services
    OSRM_BASE_URL: str = "http://router.project-osrm.org"
    DEFAULT_PRICE_PER_KM: float = 1.50  # MAD per km fallback

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, v: str | list[str]) -> list[str]:
        if isinstance(v, str):
            return [origin.strip() for origin in v.split(",") if origin.strip()]
        return v


settings = Settings()