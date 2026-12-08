"""字段校验与规范化（金额一律整数分，面积最多两位小数）。"""

from __future__ import annotations

import unicodedata
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from crm.config import amount_max_fen
from crm.errors import ValidationFailed

MAX_SEATS = 2000
MAX_AREA_SQM = Decimal("100000")
AREA_QUANTUM = Decimal("0.01")


def add_years(value: date, years: int) -> date:
    """按自然年加年；2 月 29 日落到 2 月 28 日。"""
    try:
        return value.replace(year=value.year + years)
    except ValueError:
        return value.replace(year=value.year + years, month=2, day=28)


def normalize_name(raw: object) -> str:
    """NFKC 规范化 + 折叠空白；长度按 Unicode 字符数计 2–100。"""
    if not isinstance(raw, str):
        raise ValidationFailed("name 必须是字符串", ["name"])
    value = " ".join(unicodedata.normalize("NFKC", raw).split())
    if not 2 <= len(value) <= 100:
        raise ValidationFailed("name 规范化后必须为 2–100 字", ["name"])
    return value


def normalize_optional_text(raw: object, *, field: str, max_length: int) -> str | None:
    """可选文本：空白折叠，空串归一为 None；超长报 422。"""
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ValidationFailed(f"{field} 必须是字符串", [field])
    value = " ".join(unicodedata.normalize("NFKC", raw).split())
    if value == "":
        return None
    if len(value) > max_length:
        raise ValidationFailed(f"{field} 不能超过 {max_length} 字", [field])
    return value


def validate_amount_fen(raw: object) -> int:
    """整数分，0 ≤ 金额 ≤ CRM_AMOUNT_MAX_FEN。"""
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise ValidationFailed(
            "expected_first_year_amount_fen 必须是整数分",
            ["expected_first_year_amount_fen"],
        )
    maximum = amount_max_fen()
    if not 0 <= raw <= maximum:
        raise ValidationFailed(
            f"expected_first_year_amount_fen 必须在 0–{maximum} 分之间",
            ["expected_first_year_amount_fen"],
        )
    return raw


def validate_seats(raw: object) -> int | None:
    """seats_needed：0–2000 的整数，允许缺省。"""
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise ValidationFailed("seats_needed 必须是整数", ["seats_needed"])
    if not 0 <= raw <= MAX_SEATS:
        raise ValidationFailed(f"seats_needed 必须在 0–{MAX_SEATS} 之间", ["seats_needed"])
    return raw


def validate_area(raw: object) -> Decimal | None:
    """area_sqm：0–100000，最多两位小数，统一量化到 0.01。"""
    if raw is None:
        return None
    if isinstance(raw, bool):
        raise ValidationFailed("area_sqm 必须是数字", ["area_sqm"])
    try:
        value = raw if isinstance(raw, Decimal) else Decimal(str(raw))
    except (InvalidOperation, ValueError) as exc:
        raise ValidationFailed("area_sqm 必须是数字", ["area_sqm"]) from exc
    if not value.is_finite():
        raise ValidationFailed("area_sqm 必须是有限数字", ["area_sqm"])
    exponent = value.as_tuple().exponent
    if exponent < -2:
        raise ValidationFailed("area_sqm 最多两位小数", ["area_sqm"])
    if not Decimal("0") <= value <= MAX_AREA_SQM:
        raise ValidationFailed("area_sqm 必须在 0–100000 之间", ["area_sqm"])
    return value.quantize(AREA_QUANTUM)


def validate_expected_close_date(raw: object, *, today: date | None = None) -> date | None:
    """expected_close_date 不晚于当天 + 2 个自然年；允许历史日期（存量数据补录）。"""
    if raw is None:
        return None
    if isinstance(raw, datetime) or not isinstance(raw, date):
        raise ValidationFailed("expected_close_date 必须是日期（YYYY-MM-DD）", ["expected_close_date"])
    limit = add_years(today or date.today(), 2)
    if raw > limit:
        raise ValidationFailed(
            f"expected_close_date 不得晚于 {limit.isoformat()}",
            ["expected_close_date"],
        )
    return raw
