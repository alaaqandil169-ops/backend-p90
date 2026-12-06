"""Settings read from environment variables (.env supported)."""
import os

from dotenv import load_dotenv

load_dotenv()


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


class Settings:
    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///./scholarships.db")
    SECRET_KEY: str = os.getenv("SECRET_KEY", "dev-only-secret-change-me-before-deploying-32b")
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_MINUTES: int = int(os.getenv("ACCESS_TOKEN_MINUTES", "480"))
    CORS_ORIGINS: list[str] = [
        o.strip()
        for o in os.getenv(
            "CORS_ORIGINS",
            "http://localhost:8080,http://127.0.0.1:5500,http://localhost:5500,https://alaaqandil169-ops.github.io",
        ).split(",")
        if o.strip()
    ]
    UPLOAD_DIR: str = os.getenv("UPLOAD_DIR", "./uploads")
    CV_MAX_BYTES: int = 5 * 1024 * 1024  # must match the frontend (CONFIG.CV_MAX_SIZE_MB)
    EMBEDDING_BACKEND: str = os.getenv("EMBEDDING_BACKEND", "lexical").lower()
    SEED_DEMO_DATA: bool = _bool("SEED_DEMO_DATA", True)

    # Match thresholds (same as the frontend MATCH_THRESHOLDS)
    MATCH_HIGH: float = 80
    MATCH_MEDIUM: float = 60


settings = Settings()
