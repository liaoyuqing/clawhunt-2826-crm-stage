"""运行时配置：全部来自环境变量，仓库不保存任何凭据。"""

from __future__ import annotations

import os

DEFAULT_AMOUNT_MAX_FEN = 100_000_000_000


class ConfigurationError(RuntimeError):
    """必需的环境变量缺失或取值非法。"""


def database_url() -> str:
    """读取数据库连接串；缺失时直接失败，避免悄悄连到错误的库。"""
    url = (os.getenv("DATABASE_URL") or "").strip()
    if not url:
        raise ConfigurationError(
            "环境变量 DATABASE_URL 未设置，例如 "
            "postgresql+psycopg://crm_app:<password>@localhost:5432/crm_stage"
        )
    return url


def amount_max_fen() -> int:
    """金额上限（分），默认 10^11；每次调用读取环境变量，便于运维调整与测试覆盖。"""
    raw = (os.getenv("CRM_AMOUNT_MAX_FEN") or "").strip()
    if not raw:
        return DEFAULT_AMOUNT_MAX_FEN
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigurationError("CRM_AMOUNT_MAX_FEN 必须是整数（单位：分）") from exc
    if value <= 0:
        raise ConfigurationError("CRM_AMOUNT_MAX_FEN 必须为正整数（单位：分）")
    return value
