"""边界与审计：lost 重开 90 天窗口、关单字段清理、历史表记录。"""

from __future__ import annotations

from datetime import timedelta

from tests.support import age_closed_at, change_stage, ready_opportunity, stage_history, walk

LOST = [{"to_stage": "negotiation"}, {"to_stage": "lost", "lost_reason": "预算冻结"}]


def test_reopen_just_inside_window_succeeds(client, db):
    opportunity = ready_opportunity(client)
    walk(client, opportunity, LOST)
    age_closed_at(db, opportunity["id"], timedelta(days=90) - timedelta(seconds=60))

    response = change_stage(client, opportunity["id"], "discovery", note="客户重新立项")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["stage"] == "discovery"
    assert body["win_probability"] == 10
    assert body["closed_at"] is None
    assert body["lost_reason"] is None
    assert body["signed_at"] is None


def test_reopen_just_outside_window_is_409(client, db):
    opportunity = ready_opportunity(client)
    walk(client, opportunity, LOST)
    age_closed_at(db, opportunity["id"], timedelta(days=90) + timedelta(seconds=60))

    response = change_stage(client, opportunity["id"], "discovery", note="客户重新立项")
    assert response.status_code == 409
    assert response.json()["code"] == "CRM_STAGE_INVALID_TRANSITION"


def test_reopen_appends_history_and_can_close_again(client):
    opportunity = ready_opportunity(client)
    walk(
        client,
        opportunity,
        LOST
        + [{"to_stage": "discovery", "note": "客户重新立项"}],
    )

    history = stage_history(client, opportunity["id"])
    assert [item["to_stage"] for item in history] == [
        "discovery",
        "negotiation",
        "lost",
        "discovery",
    ]
    assert history[-1]["from_stage"] == "lost"
    assert history[-1]["note"] == "客户重新立项"
    assert history[-1]["win_probability"] == 10


def test_backward_note_whitespace_is_rejected(client):
    opportunity = ready_opportunity(client)
    walk(client, opportunity, [{"to_stage": "proposal"}])

    response = change_stage(client, opportunity["id"], "site_visit", note="   ")
    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "CRM_STAGE_INVALID_TRANSITION"
    assert body["details"]["missing"] == ["note"]


def test_lost_reason_whitespace_is_rejected(client):
    opportunity = ready_opportunity(client)
    walk(client, opportunity, [{"to_stage": "negotiation"}])

    response = change_stage(client, opportunity["id"], "lost", lost_reason="   ")
    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "CRM_STAGE_INVALID_TRANSITION"
    assert body["details"]["missing"] == ["lost_reason"]


def test_stage_history_order_and_initial_row(client):
    opportunity = ready_opportunity(client)
    history = stage_history(client, opportunity["id"])
    assert len(history) == 1
    assert history[0]["from_stage"] is None
    assert history[0]["to_stage"] == "discovery"
    assert history[0]["note"] is None
