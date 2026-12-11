from functools import lru_cache

from pydantic import computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables (and an optional .env file)."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    PROJECT_NAME: str = "Cross-Border Smart Freight Tracking & Visibility Platform"
    API_V1_PREFIX: str = "/api/v1"
    ENVIRONMENT: str = "development"

    # PostgreSQL / PostGIS
    POSTGRES_USER: str = "freight"
    POSTGRES_PASSWORD: str = "freight_secret"
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str = "freight_db"
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 20
    DB_ECHO: bool = False

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"

    # Security
    SECRET_KEY: str = "change-me-in-production-use-openssl-rand-hex-32"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    # OSRM (HMM map matching). Unreachable -> graceful fallback to EKF output.
    OSRM_BASE_URL: str = "http://osrm:5000"
    OSRM_TIMEOUT_SECONDS: float = 2.0
    OSRM_RETRY_COOLDOWN_SECONDS: int = 60

    # Machine-learning artifacts (XGBoost ETA, Isolation Forest)
    ML_MODEL_DIR: str = "ml_models"

    # Anomaly detection thresholds
    LONG_STOP_THRESHOLD_MINUTES: int = 120
    ROUTE_DEVIATION_THRESHOLD_M: float = 500.0

    # Shared key that clip-on IoT trackers send as X-Device-Key (they cannot log in).
    DEVICE_INGEST_KEY: str = "dev-device-ingest-key"

    # Admin-only demo simulator that drives virtual trucks (for demonstrations without GPS hardware).
    DEMO_SIMULATOR_ENABLED: bool = True

    # Comma-separated list of allowed CORS origins
    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"

    @computed_field  # type: ignore[prop-decorator]
    @property
    def DATABASE_URL(self) -> str:
        return (
            f"postgresql+asyncpg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
