"""AC3：默认赢率写入与 lost 关闭时的归零/关单时间。"""

from __future__ import annotations

import pytest

from tests.support import change_stage, create_opportunity, ready_opportunity, walk


def test_ac3_negotiation_is_75_then_lost_is_0_with_closed_at(client):
    opportunity = ready_opportunity(client)
    negotiation = change_stage(client, opportunity["id"], "negotiation")
    assert negotiation.status_code == 200, negotiation.text
    assert negotiation.json()["win_probability"] == 75
    assert negotiation.json()["stage"] == "negotiation"
    assert negotiation.json()["closed_at"] is None

    lost = change_stage(client, opportunity["id"], "lost", lost_reason="预算冻结")
    assert lost.status_code == 200, lost.text
    body = lost.json()
    assert body["stage"] == "lost"
    assert body["win_probability"] == 0
    assert body["closed_at"] is not None
    assert body["lost_reason"] == "预算冻结"


def test_ac3_won_is_100_with_closed_at_and_signed_at(client):
    opportunity = ready_opportunity(client)
    won = walk(client, opportunity, [{"to_stage": "negotiation"}, {"to_stage": "won"}])

    assert won["win_probability"] == 100
    assert won["closed_at"] is not None
    assert won["signed_at"] is not None


DEFAULT_CASES = [
    ("discovery", 10, []),
    ("site_visit", 25, [{"to_stage": "site_visit"}]),
    ("proposal", 50, [{"to_stage": "proposal"}]),
    ("negotiation", 75, [{"to_stage": "negotiation"}]),
    ("won", 100, [{"to_stage": "negotiation"}, {"to_stage": "won"}]),
    ("lost", 0, [{"to_stage": "negotiation"}, {"to_stage": "lost", "lost_reason": "预算冻结"}]),
]


@pytest.mark.parametrize("stage,expected,steps", DEFAULT_CASES)
def test_default_probability_per_stage(client, stage, expected, steps):
    opportunity = ready_opportunity(client)
    body = walk(client, opportunity, steps) if steps else opportunity
    assert body["stage"] == stage
    assert body["win_probability"] == expected


@pytest.mark.parametrize("probability", [0, 1, 42, 99, 100])
def test_open_stage_probability_override_is_accepted(client, probability):
    opportunity = ready_opportunity(client)
    response = change_stage(client, opportunity["id"], "proposal", win_probability=probability)

    assert response.status_code == 200, response.text
    assert response.json()["win_probability"] == probability


@pytest.mark.parametrize("probability", [-1, 101, 1000])
def test_probability_override_out_of_range_is_422(client, probability):
    opportunity = ready_opportunity(client)
    response = change_stage(client, opportunity["id"], "proposal", win_probability=probability)

    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "CRM_VALIDATION_ERROR"
    assert body["details"] == ["win_probability"]


def test_probability_override_is_ignored_when_closing_as_lost(client):
    opportunity = ready_opportunity(client)
    response = change_stage(
        client, opportunity["id"], "lost", lost_reason="预算冻结", win_probability=42
    )
    assert response.status_code == 200
    assert response.json()["win_probability"] == 0


def test_probability_override_is_ignored_when_closing_as_won(client):
    opportunity = ready_opportunity(client)
    response = change_stage(client, opportunity["id"], "won", win_probability=42)
    assert response.status_code == 200
    assert response.json()["win_probability"] == 100


def test_stage_changed_at_moves_forward_on_each_transition(client):
    opportunity = ready_opportunity(client)
    first = opportunity["stage_changed_at"]
    second = change_stage(client, opportunity["id"], "site_visit").json()["stage_changed_at"]
    third = change_stage(client, opportunity["id"], "proposal").json()["stage_changed_at"]

    assert first <= second <= third
