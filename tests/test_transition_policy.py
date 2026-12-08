"""阶段流转规则单元测试：纯函数层穷举合法/非法流转（不含数据库）。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from crm.errors import InvalidTransition, StageRequirementMissing, ValidationFailed
from crm.state.opportunity import (
    DEFAULT_WIN_PROBABILITY,
    LOST_REOPEN_WINDOW,
    allowed_actions,
    plan_stage_change,
)

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)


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


def plan(current, target, *, note=None, lost_reason=None, probability=None, opp=None):
    return plan_stage_change(
        current_stage=current,
        to_stage=target,
        note=note,
        lost_reason=lost_reason,
        win_probability=probability,
        opportunity=snapshot() if opp is None else opp,
        now=NOW,
    )


LEGAL_OPEN_TRANSITIONS = [
    ("discovery", "site_visit", None, 25),
    ("discovery", "proposal", None, 50),
    ("discovery", "negotiation", None, 75),
    ("site_visit", "proposal", None, 50),
    ("site_visit", "negotiation", None, 75),
    ("proposal", "negotiation", None, 75),
    ("negotiation", "proposal", "客户要求回退补充方案", 50),
    ("proposal", "site_visit", "客户改期复勘", 25),
    ("site_visit", "discovery", "客户暂缓立项", 10),
]


@pytest.mark.parametrize("current,target,note,expected", LEGAL_OPEN_TRANSITIONS)
def test_legal_open_transitions_and_default_probability(current, target, note, expected):
    result = plan(current, target, note=note)
    assert result.to_stage == target
    assert result.win_probability == expected == DEFAULT_WIN_PROBABILITY[target]
    assert result.stage_changed_at == NOW
    assert result.closed_at is None and result.clear_closed_at is False
    assert result.note == note


@pytest.mark.parametrize("current", ["discovery", "site_visit", "proposal", "negotiation"])
def test_any_open_stage_can_be_marked_lost(current):
    result = plan(current, "lost", lost_reason="预算冻结")
    assert result.to_stage == "lost"
    assert result.win_probability == 0
    assert result.closed_at == NOW
    assert result.lost_reason == "预算冻结"


@pytest.mark.parametrize("current", ["proposal", "negotiation", "discovery", "site_visit"])
def test_any_open_stage_can_be_marked_won_and_signs_today(current):
    result = plan(current, "won")
    assert result.win_probability == 100
    assert result.closed_at == NOW
    assert result.signed_at == NOW


def test_won_keeps_existing_signed_at_when_present():
    signed = datetime(2026, 11, 30, 9, 30, tzinfo=timezone.utc)
    result = plan("negotiation", "won", opp=snapshot(signed_at=signed))
    assert result.signed_at == signed


def test_lost_reopen_within_window_clears_close_fields():
    closed = NOW - LOST_REOPEN_WINDOW + timedelta(hours=1)
    result = plan(
        "lost",
        "discovery",
        note="客户重新立项",
        opp=snapshot(closed_at=closed, signed_at=None),
    )
    assert result.win_probability == 10
    assert result.clear_closed_at is True
    assert result.clear_lost_reason is True
    assert result.lost_reason is None
    assert result.note == "客户重新立项"


def test_open_stage_probability_can_be_overridden():
    assert plan("discovery", "proposal", probability=42).win_probability == 42
    assert plan("discovery", "negotiation", probability=0).win_probability == 0
    assert plan("proposal", "site_visit", note="回退", probability=100).win_probability == 100


def test_closed_stage_ignores_probability_override():
    assert plan("negotiation", "lost", lost_reason="预算冻结", probability=42).win_probability == 0
    assert plan("negotiation", "won", probability=42).win_probability == 100


@pytest.mark.parametrize("probability", [-1, 101, 1000])
def test_probability_out_of_range_is_rejected(probability):
    with pytest.raises(ValidationFailed) as error:
        plan("discovery", "proposal", probability=probability)
    assert error.value.status_code == 422
    assert error.value.details == ["win_probability"]


INVALID_TRANSITIONS = [
    ("proposal", "discovery", None, "回退超过一级"),
    ("negotiation", "site_visit", None, "回退超过一级"),
    ("negotiation", "discovery", None, "回退超过两级"),
    ("won", "negotiation", None, "won 不能回退"),
    ("won", "discovery", None, "won 不能回退"),
    ("won", "lost", None, "won 不能改判"),
    ("lost", "proposal", None, "lost 只能重开为 discovery"),
    ("lost", "negotiation", None, "lost 只能重开为 discovery"),
    ("lost", "won", None, "lost 只能重开为 discovery"),
    ("discovery", "discovery", None, "同阶段"),
    ("negotiation", "negotiation", None, "同阶段"),
]


@pytest.mark.parametrize("current,target,reason,label", INVALID_TRANSITIONS)
def test_illegal_transitions_return_409(current, target, reason, label):
    with pytest.raises(InvalidTransition) as error:
        plan(current, target, lost_reason=reason)
    assert error.value.status_code == 409
    assert error.value.code == "CRM_STAGE_INVALID_TRANSITION"
    assert error.value.details["missing"] == []
    assert error.value.details["allowed_actions"] == allowed_actions(
        current, snapshot(), NOW
    )


def test_allowed_actions_matrix():
    assert allowed_actions("discovery", snapshot(), NOW) == [
        "site_visit", "proposal", "negotiation", "won", "lost",
    ]
    assert allowed_actions("negotiation", snapshot(), NOW) == ["won", "lost", "proposal"]
    assert allowed_actions("won", snapshot(), NOW) == []


def test_allowed_actions_for_lost_depends_on_reopen_window():
    inside = snapshot(closed_at=NOW - timedelta(days=89))
    outside = snapshot(closed_at=NOW - timedelta(days=91))
    assert allowed_actions("lost", inside, NOW) == ["discovery"]
    assert allowed_actions("lost", outside, NOW) == []


def test_backward_with_note_details_shape():
    with pytest.raises(InvalidTransition) as error:
        plan("proposal", "site_visit", note=None)
    assert error.value.details == {
        "missing": ["note"],
        "allowed_actions": ["negotiation", "won", "lost", "site_visit"],
    }


def test_lost_reopen_after_90_days_is_rejected():
    closed = NOW - LOST_REOPEN_WINDOW - timedelta(seconds=1)
    with pytest.raises(InvalidTransition):
        plan("lost", "discovery", note="客户重新立项", opp=snapshot(closed_at=closed))


def test_lost_reopen_at_exact_window_boundary_is_allowed():
    closed = NOW - LOST_REOPEN_WINDOW
    result = plan("lost", "discovery", note="客户重新立项", opp=snapshot(closed_at=closed))
    assert result.to_stage == "discovery"


@pytest.mark.parametrize("note", [None, "", "   "])
def test_backward_transition_requires_note(note):
    with pytest.raises(InvalidTransition) as error:
        plan("negotiation", "proposal", note=note)
    assert error.value.status_code == 409
    assert error.value.code == "CRM_STAGE_INVALID_TRANSITION"
    assert error.value.details["missing"] == ["note"]
    assert error.value.details["allowed_actions"] == ["won", "lost", "proposal"]


@pytest.mark.parametrize("reason", [None, "", "  "])
def test_lost_requires_lost_reason(reason):
    with pytest.raises(InvalidTransition) as error:
        plan("proposal", "lost", lost_reason=reason)
    assert error.value.status_code == 409
    assert error.value.details["missing"] == ["lost_reason"]
    assert error.value.details["allowed_actions"] == ["negotiation", "won", "lost", "site_visit"]


def test_lost_reopen_requires_note():
    closed = NOW - timedelta(days=3)
    with pytest.raises(InvalidTransition) as error:
        plan("lost", "discovery", opp=snapshot(closed_at=closed))
    assert error.value.status_code == 409
    assert error.value.details == {"missing": ["note"], "allowed_actions": ["discovery"]}


def test_admission_missing_fields_are_cumulative_and_ordered():
    with pytest.raises(StageRequirementMissing) as error:
        plan(
            "discovery",
            "proposal",
            opp=snapshot(expected_first_year_amount_fen=0, membership_tier=None),
        )
    assert error.value.details == ["expected_first_year_amount_fen", "membership_tier"]


@pytest.mark.parametrize(
    "opp,expected",
    [
        ({"membership_tier": None}, ["membership_tier"]),
        ({"space_type": None}, ["space_type"]),
        ({"space_type": "hot_desk", "seats_needed": None}, ["seats_needed"]),
        ({"space_type": "hot_desk", "seats_needed": 0}, ["seats_needed"]),
        ({"space_type": "private_office", "area_sqm": None}, ["area_sqm"]),
        ({"space_type": "suite", "area_sqm": Decimal("0")}, ["area_sqm"]),
    ],
)
def test_negotiation_admission_fields(opp, expected):
    with pytest.raises(StageRequirementMissing) as error:
        plan("discovery", "negotiation", opp=snapshot(**opp))
    assert error.value.details == expected


@pytest.mark.parametrize(
    "opp",
    [
        {"space_type": "hot_desk", "seats_needed": 1, "area_sqm": None},
        {"space_type": "fixed_desk", "seats_needed": 8},
        {"space_type": "private_office", "area_sqm": Decimal("0.01")},
        {"space_type": "suite", "area_sqm": Decimal("100000")},
    ],
)
def test_negotiation_admission_passes_when_fields_satisfied(opp):
    assert plan("discovery", "negotiation", opp=snapshot(**opp)).to_stage == "negotiation"
