import logging
import os
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .database import Base, SessionLocal, engine
from .errors import register_error_handlers
from .routers import admin, applications, auth, providers, scholarships, students

log = logging.getLogger("app")


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.SECRET_KEY.startswith("dev-only") or settings.SECRET_KEY.startswith("change-me"):
        log.warning("SECRET_KEY is the default dev value — set a long random SECRET_KEY before deploying!")
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    Base.metadata.create_all(engine)  # creates missing tables (use Alembic if you start changing the schema)
    if settings.SEED_DEMO_DATA:
        from .seed import seed_if_empty

        with SessionLocal() as db:
            seed_if_empty(db)
    yield


app = FastAPI(title="Smart Scholarships API", version="1.0.0", lifespan=lifespan)
register_error_handlers(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept", "Accept-Language"],
    allow_credentials=False,  # the frontend sends a Bearer header, not cookies
)

api = APIRouter(prefix="/api/v1")
for module in (auth, students, scholarships, applications, providers, admin):
    api.include_router(module.router)


@api.get("/health", tags=["meta"])
def health():
    return {"status": "ok"}


app.include_router(api)
