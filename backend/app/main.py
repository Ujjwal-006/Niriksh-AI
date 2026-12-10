from contextlib import asynccontextmanager
import logging
import sys

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.logging import setup_logging
from app.core.middleware import HardeningObservabilityMiddleware
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.services.copilot.auto_reply import cancel_all_auto_replies
from app.services.rag.service import seed_default_preloaded_qa

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    setup_logging(settings.DEBUG, settings.LOG_FORMAT)
    settings.validate_secrets()
    logger.info("Starting %s v%s (%s)", settings.APP_NAME, settings.APP_VERSION, settings.ENVIRONMENT)
    if settings.AUTO_CREATE_TABLES:
        Base.metadata.create_all(bind=engine)
        logger.info("Database tables ensured via SQLAlchemy metadata")
        if settings.ENVIRONMENT.lower() == "development" and "pytest" not in sys.modules:
            with SessionLocal() as db:
                seeded_qa = seed_default_preloaded_qa(db)
                if seeded_qa:
                    logger.info("Seeded %d starter pre-stored Q&A pairs", seeded_qa)
    yield
    cancel_all_auto_replies()
    logger.info("Shutting down %s", settings.APP_NAME)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        openapi_url=f"{settings.API_PREFIX}/openapi.json",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    app.add_middleware(HardeningObservabilityMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(api_router, prefix=settings.API_PREFIX)
    return app


app = create_app()
