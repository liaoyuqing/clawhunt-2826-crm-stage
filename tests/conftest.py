"""测试夹具：真实 PostgreSQL 16 + Alembic 迁移 + 每例清表。"""

from __future__ import annotations

import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
#: 默认值与 compose.yml 的本地开发库一致；CI 与本机实测通过 TEST_DATABASE_URL 覆盖。
DEFAULT_TEST_DATABASE_URL = "postgresql+psycopg://crm_app@localhost:5432/crm_stage_test"
TEST_DATABASE_URL = (os.environ.get("TEST_DATABASE_URL") or DEFAULT_TEST_DATABASE_URL).strip()
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ.setdefault("CRM_AMOUNT_MAX_FEN", "100000000000")

import psycopg  # noqa: E402
import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

from app.main import app  # noqa: E402
from crm.db import SessionLocal, engine  # noqa: E402


def alembic_config() -> Config:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    return config


def _ensure_database() -> None:
    url = make_url(TEST_DATABASE_URL)
    database = url.database or ""
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", database):
        raise RuntimeError(f"TEST_DATABASE_URL 的库名不合法：{database!r}")
    # 连接参数从 TEST_DATABASE_URL 解析，仓库内不保存任何凭据。
    connection_kwargs = {
        "host": url.host,
        "port": url.port or 5432,
        "user": url.username,
        "password": url.password,
        "dbname": "postgres",
        "autocommit": True,
    }
    with psycopg.connect(**connection_kwargs) as connection:
        row = connection.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (database,)
        ).fetchone()
        if row is None:
            connection.execute(f'CREATE DATABASE "{database}"')


@pytest.fixture(scope="session", autouse=True)
def database_schema():
    """每个测试会话重建 public schema 并从零跑迁移，保证可复跑。"""
    _ensure_database()
    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))
    command.upgrade(alembic_config(), "head")
    yield


@pytest.fixture(autouse=True)
def clean_tables(database_schema):
    """每个用例前清空业务表（保留 alembic_version）。"""
    with engine.begin() as connection:
        connection.execute(
            text(
                "TRUNCATE TABLE crm_opportunity_stage_history, crm_opportunity "
                "RESTART IDENTITY CASCADE"
            )
        )
    yield


@pytest.fixture(scope="session")
def client(database_schema):
    """整个会话复用一个 TestClient（启动开销大），数据隔离仍由 clean_tables 保证。"""
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def db(clean_tables):
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture(scope="session")
def migration_config(database_schema):
    return alembic_config()
