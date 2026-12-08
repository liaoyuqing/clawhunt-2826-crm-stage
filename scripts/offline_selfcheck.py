"""离线自检：不连 PostgreSQL、不读 DATABASE_URL，只验证纯状态机与字段校验。

这个脚本与 tests/test_transition_policy.py 共用同一套流转规则表，用来在没有数据库的 CI
（或本地）快速证明核心判据没有被改坏；真实库集成证据仍由 pytest + PostgreSQL 16 提供。
"""

from __future__ import annotations

import sys
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from crm.errors import InvalidTransition, StageRequirementMissing, ValidationFailed
from crm.state.opportunity import (
    DEFAULT_WIN_PROBABILITY,
    LOST_REOPEN_WINDOW,
    allowed_actions,
    plan_stage_change,
)
from crm.validation import (
    normalize_name,
    validate_amount_fen,
    validate_area,
    validate_seats,
)

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)

CHECKED = 0


def snapshot(**overrides):
    base = {
        "expected_first_year_amount_fen": 96_000_000,
        "membership_tier": "gold",
        "space_type": "private_office",
        "area_sqm": Decimal("128.50"),
        "seats_needed": None,
        "closed_at": None,
        "signed_at": None,
    }
    base.update(overrides)
    return base


def plan(current, target, *, note=None, lost_reason=None, opp=None):
    return plan_stage_change(
        current_stage=current,
        to_stage=target,
        note=note,
        lost_reason=lost_reason,
        win_probability=None,
        opportunity=snapshot() if opp is None else opp,
        now=NOW,
    )


def ok(label):
    global CHECKED
    CHECKED += 1
    print(f"  [ok] {label}")


@contextmanager
def expect_error(exc_type, label, *, status, missing=None):
    try:
        yield
    except exc_type as error:
        assert error.status_code == status, (label, error.status_code)
        if missing is not None:
            assert error.details["missing"] == missing, (label, error.details)
            assert error.details["allowed_actions"], label
        ok(label)
    else:
        raise AssertionError(f"{label}: 预期 {exc_type.__name__}，实际成功")


def check_legal_and_illegal():
    legal_open = [
        ("discovery", "site_visit", None),
        ("discovery", "proposal", None),
        ("discovery", "negotiation", None),
        ("site_visit", "proposal", None),
        ("site_visit", "negotiation", None),
        ("proposal", "negotiation", None),
        ("negotiation", "proposal", "客户要求回退补充方案"),
        ("proposal", "site_visit", "客户改期复勘"),
        ("site_visit", "discovery", "客户暂缓立项"),
    ]
    legal_lost = [("discovery",), ("site_visit",), ("proposal",), ("negotiation",)]
    legal_won = [("discovery",), ("site_visit",), ("proposal",), ("negotiation",)]
    legal = len(legal_open) + len(legal_lost) + len(legal_won) + 1
    illegal_cases = [
        ("proposal", "discovery"),
        ("negotiation", "site_visit"),
        ("negotiation", "discovery"),
        ("won", "negotiation"),
        ("won", "discovery"),
        ("won", "lost"),
        ("lost", "proposal"),
        ("lost", "negotiation"),
        ("lost", "won"),
        ("discovery", "discovery"),
        ("negotiation", "negotiation"),
    ]
    illegal_missing = [
        ("site_visit", "discovery", "note"),
        ("proposal", "site_visit", "note"),
        ("negotiation", "proposal", "note"),
    ]
    illegal = len(illegal_cases) + len(illegal_missing) + 3 + 1

    print(f"合法流转用例 {legal} 条，非法流转用例 {illegal} 条")
    for current, target, note in legal_open:
        result = plan(current, target, note=note)
        assert result.to_stage == target
        assert result.win_probability == DEFAULT_WIN_PROBABILITY[target]
        ok(f"{current} -> {target} 赢率 {result.win_probability}")
    for (current,) in legal_lost:
        result = plan(current, "lost", lost_reason="预算冻结")
        assert result.win_probability == 0 and result.closed_at == NOW
        ok(f"{current} -> lost 赢率 0 且 closed_at 写入")
    for (current,) in legal_won:
        result = plan(current, "won")
        assert result.win_probability == 100 and result.signed_at == NOW
        ok(f"{current} -> won 赢率 100 且 signed_at 补齐")
    closed = NOW - LOST_REOPEN_WINDOW + timedelta(hours=1)
    result = plan("lost", "discovery", note="客户重新立项", opp=snapshot(closed_at=closed))
    assert result.clear_closed_at and result.clear_lost_reason
    ok("lost 窗口内重开 discovery 清空关单字段")

    for current, target in illegal_cases:
        with expect_error(InvalidTransition, f"{current} -> {target} 返回 409", status=409):
            plan(current, target)
    for current, target, field in illegal_missing:
        with expect_error(
            InvalidTransition,
            f"{current} -> {target} 缺 {field} 返回 409",
            status=409,
            missing=[field],
        ):
            plan(current, target)
    for reason in (None, "", "   "):
        with expect_error(
            InvalidTransition, "转 lost 缺 lost_reason 返回 409", status=409, missing=["lost_reason"]
        ):
            plan("proposal", "lost", lost_reason=reason)
    over = snapshot(closed_at=NOW - LOST_REOPEN_WINDOW - timedelta(seconds=1))
    with expect_error(
        InvalidTransition, "lost 超过 90 天重开返回 409", status=409
    ):
        plan("lost", "discovery", note="客户重新立项", opp=over)
    assert allowed_actions("proposal", snapshot(), NOW) == [
        "negotiation", "won", "lost", "site_visit",
    ]
    assert allowed_actions("lost", snapshot(closed_at=NOW - timedelta(days=91)), NOW) == []
    ok("allowed_actions 与 90 天窗口联动")


def check_admission():
    with expect_error(
        StageRequirementMissing, "进 proposal 缺 membership_tier 返回 422", status=422
    ):
        plan("discovery", "proposal", opp=snapshot(membership_tier=None))
    try:
        plan("discovery", "proposal", opp=snapshot(expected_first_year_amount_fen=0))
    except StageRequirementMissing as error:
        assert error.details == ["expected_first_year_amount_fen"]
        ok("进 proposal 金额为 0 返回 422 details 为字段名")
    else:
        raise AssertionError("金额为 0 应被拒绝")


def check_validation():
    assert normalize_name("  示例   科技 ") == "示例 科技"
    assert normalize_name("ＳＨＯＷ") == "SHOW"
    ok("名称 NFKC + 空白折叠")
    for bad in (" 张 ", "", "名" * 101):
        try:
            normalize_name(bad)
        except ValidationFailed:
            ok(f"名称长度 {len(bad)} 被拒绝")
        else:
            raise AssertionError(f"名称 {bad!r} 应被拒绝")
    assert validate_amount_fen(0) == 0
    assert validate_amount_fen(100_000_000_000) == 100_000_000_000
    try:
        validate_amount_fen(100_000_000_001)
    except ValidationFailed:
        ok("金额上界 100000000000 通过、+1 拒绝")
    else:
        raise AssertionError("金额上界 +1 应被拒绝")
    assert validate_seats(2000) == 2000
    try:
        validate_seats(2001)
    except ValidationFailed:
        ok("座位 2000 通过、2001 拒绝")
    else:
        raise AssertionError("座位 2001 应被拒绝")
    assert validate_area("100000") == Decimal("100000.00")
    for bad in ("100000.01", "12.345", "-0.01"):
        try:
            validate_area(bad)
        except ValidationFailed:
            ok(f"面积 {bad} 被拒绝")
        else:
            raise AssertionError(f"面积 {bad} 应被拒绝")


def main():
    print("offline selfcheck: 纯状态机 + 字段校验（不连数据库）")
    check_legal_and_illegal()
    check_admission()
    check_validation()
    print(f"OFFLINE SELFCHECK PASS, {CHECKED} 项断言")


if __name__ == "__main__":
    main()
