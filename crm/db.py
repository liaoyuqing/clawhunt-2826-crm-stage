"""数据库引擎与会话（同步 SQLAlchemy 2.0 + psycopg 3）。"""

from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from crm.config import database_url

engine = create_engine(database_url(), pool_pre_ping=True, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_session() -> Iterator[Session]:
    """FastAPI 依赖：请求级会话，异常时不提交即回滚。"""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
