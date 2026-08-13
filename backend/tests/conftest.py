import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.db import get_db
from app.main import app
from app.models.base import Base
from app import models  # noqa: F401  -- đăng ký toàn bộ model vào Base.metadata


@pytest.fixture()
def db_session():
    # StaticPool: 1 connection duy nhất cho toàn bộ engine, bắt buộc khi fixture `client`
    # gọi endpoint qua TestClient — FastAPI chạy sync path operation trong threadpool khác
    # thread hiện tại, nếu không dùng StaticPool mỗi thread mới sẽ thấy 1 DB :memory: trống riêng.
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    session_local = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = session_local()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(db_session):
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)
