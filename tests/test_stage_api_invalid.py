"""AC1（非法）：≥8 条参数化用例，覆盖跳级/退两级、won 回退、lost 超窗重开。"""

from __future__ import annotations

from datetime import timedelta

import pytest

from tests.support import age_closed_at, change_stage, ready_opportunity, walk

CHAINS = {
    "discovery": [],
    "site_visit": [{"to_stage": "site_visit"}],
    "proposal": [{"to_stage": "proposal"}],
    "negotiation": [{"to_stage": "negotiation"}],
    "won": [{"to_stage": "negotiation"}, {"to_stage": "won"}],
    "lost": [{"to_stage": "negotiation"}, {"to_stage": "lost", "lost_reason": "预算冻结"}],
}

INVALID_CASES = [
    ("won", {"to_stage": "discovery"}, 409, "CRM_STAGE_INVALID_TRANSITION", None),
    ("won", {"to_stage": "negotiation"}, 409, "CRM_STAGE_INVALID_TRANSITION", None),
    ("won", {"to_stage": "lost", "lost_reason": "客户改判"}, 409, "CRM_STAGE_INVALID_TRANSITION", None),
    ("won", {"to_stage": "won"}, 409, "CRM_STAGE_INVALID_TRANSITION", None),
    ("lost", {"to_stage": "proposal"}, 409, "CRM_STAGE_INVALID_TRANSITION", None),
    ("lost", {"to_stage": "negotiation"}, 409, "CRM_STAGE_INVALID_TRANSITION", None),
    ("lost", {"to_stage": "won"}, 409, "CRM_STAGE_INVALID_TRANSITION", None),
    ("lost", {"to_stage": "lost", "lost_reason": "再次输单"}, 409, "CRM_STAGE_INVALID_TRANSITION", None),
    ("proposal", {"to_stage": "discovery"}, 409, "CRM_STAGE_INVALID_TRANSITION", None),
    ("negotiation", {"to_stage": "site_visit"}, 409, "CRM_STAGE_INVALID_TRANSITION", None),
    ("negotiation", {"to_stage": "discovery"}, 409, "CRM_STAGE_INVALID_TRANSITION", None),
    ("discovery", {"to_stage": "discovery"}, 409, "CRM_STAGE_INVALID_TRANSITION", None),
    ("site_visit", {"to_stage": "discovery"}, 409, "CRM_STAGE_INVALID_TRANSITION", {"missing": ["note"]}),
    ("proposal", {"to_stage": "site_visit"}, 409, "CRM_STAGE_INVALID_TRANSITION", {"missing": ["note"]}),
]


@pytest.mark.parametrize("current,payload,status,code,details", INVALID_CASES)
def test_invalid_paths_are_rejected(client, current, payload, status, code, details):
    opportunity = ready_opportunity(client)
    walk(client, opportunity, CHAINS[current])

    response = change_stage(client, opportunity["id"], payload.pop("to_stage"), **payload)
    assert response.status_code == status, response.text
    body = response.json()
    assert body["code"] == code
    if details is not None:
        for key, value in details.items():
            assert body["details"][key] == value
        assert body["details"]["allowed_actions"]


def test_lost_reopen_after_90_days_is_409(client, db):
    opportunity = ready_opportunity(client)
    walk(client, opportunity, CHAINS["lost"])
    age_closed_at(db, opportunity["id"], timedelta(days=90, minutes=5))

    response = change_stage(client, opportunity["id"], "discovery", note="客户重新立项")
    assert response.status_code == 409
    assert response.json()["code"] == "CRM_STAGE_INVALID_TRANSITION"


def test_lost_reopen_without_note_is_409(client):
    opportunity = ready_opportunity(client)
    walk(client, opportunity, CHAINS["lost"])

    response = change_stage(client, opportunity["id"], "discovery")
    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "CRM_STAGE_INVALID_TRANSITION"
    assert body["details"] == {"missing": ["note"], "allowed_actions": ["discovery"]}


def test_invalid_transition_does_not_mutate_opportunity(client):
    opportunity = ready_opportunity(client)
    walk(client, opportunity, CHAINS["won"])

    before = client.get(f"/api/crm/opportunities/{opportunity['id']}").json()
    assert change_stage(client, opportunity["id"], "negotiation").status_code == 409
    after = client.get(f"/api/crm/opportunities/{opportunity['id']}").json()
    assert after == before
