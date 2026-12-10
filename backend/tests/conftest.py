from collections.abc import Generator
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings
from app.db.base import Base
from app.db.session import get_db
from app.main import create_app


@pytest.fixture(autouse=True)
def _isolate_test_provider_env(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    """Ensure automated unit tests use explicit dev fallbacks regardless of local .env API keys."""
    for key in ("OPENAI_API_KEY", "GEMINI_API_KEY", "DEEPGRAM_API_KEY", "GNANI_API_KEY"):
        monkeypatch.setenv(key, "")
    monkeypatch.setenv("STT_PROVIDER", "dev_fallback")
    monkeypatch.setenv("LLM_PROVIDER", "dev_fallback")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    app = create_app()

    def override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
