"""字段级校验：名称规范化、金额/座位/面积/日期边界、未知字段与 404/422。"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from crm.validation import add_years
from tests.support import ORG_ID, SITE_ID, change_stage, create_opportunity, ready_opportunity

BASE = {"name": "示例科技 会员空间扩租", "org_id": ORG_ID, "site_id": SITE_ID}


def payload(**overrides):
    body = dict(BASE)
    body.update(overrides)
    return body


CREATE_CASES = [
    ("name_too_short", {"name": " 张 "}, 422, "name"),
    ("name_empty", {"name": ""}, 422, "name"),
    ("name_too_long", {"name": "名" * 101}, 422, "name"),
    ("name_max_ok", {"name": "名" * 100}, 201, None),
    ("name_two_chars_ok", {"name": "示例"}, 201, None),
    ("amount_negative", {"expected_first_year_amount_fen": -1}, 422, "expected_first_year_amount_fen"),
    ("amount_max_ok", {"expected_first_year_amount_fen": 100_000_000_000}, 201, None),
    ("amount_over_max", {"expected_first_year_amount_fen": 100_000_000_001}, 422, "expected_first_year_amount_fen"),
    ("amount_fraction", {"expected_first_year_amount_fen": 1.5}, 422, "expected_first_year_amount_fen"),
    ("seats_negative", {"seats_needed": -1}, 422, "seats_needed"),
    ("seats_over_max", {"seats_needed": 2001}, 422, "seats_needed"),
    ("seats_max_ok", {"seats_needed": 2000}, 201, None),
    ("area_negative", {"area_sqm": -0.01}, 422, "area_sqm"),
    ("area_over_max", {"area_sqm": 100000.01}, 422, "area_sqm"),
    ("area_three_decimals", {"area_sqm": 12.345}, 422, "area_sqm"),
    ("area_max_ok", {"area_sqm": 100000}, 201, None),
    ("space_type_unknown", {"space_type": "open_desk"}, 422, "space_type"),
    ("close_date_over_two_years", {"expected_close_date": str(add_years(date.today(), 2) + timedelta(days=1))}, 422, "expected_close_date"),
    ("close_date_two_years_ok", {"expected_close_date": str(add_years(date.today(), 2))}, 201, None),
    ("close_date_invalid", {"expected_close_date": "2026-13-01"}, 422, "expected_close_date"),
    ("org_id_malformed", {"org_id": "not-a-uuid"}, 422, "org_id"),
    ("name_missing", {"name": None}, 422, "name"),
]


@pytest.mark.parametrize("label,overrides,expected_status,field_name", CREATE_CASES)
def test_create_field_validation(client, label, overrides, expected_status, field_name):
    response = client.post("/api/crm/opportunities", json=payload(**overrides))
    assert response.status_code == expected_status, (label, response.text)

    if expected_status == 422:
        body = response.json()
        assert body["code"] == "CRM_VALIDATION_ERROR"
        if field_name is not None:
            assert field_name in body["details"], (label, body["details"])


def test_name_is_normalized_on_create(client):
    body = create_opportunity(client, name="  示例   科技  ")
    assert body["name"] == "示例 科技"


def test_full_width_name_is_nfkc_normalized(client):
    body = create_opportunity(client, name="  ＡＢＣ  科技 ")
    assert body["name"] == "ABC 科技"


def test_patch_cannot_blank_name(client):
    opportunity = ready_opportunity(client)
    response = client.patch(f"/api/crm/opportunities/{opportunity['id']}", json={"name": None})
    assert response.status_code == 422
    assert "name" in response.json()["details"]


def test_patch_empty_body_is_422(client):
    opportunity = ready_opportunity(client)
    response = client.patch(f"/api/crm/opportunities/{opportunity['id']}", json={})
    assert response.status_code == 422
    assert response.json()["details"] == ["body"]


def test_unknown_opportunity_is_404(client):
    missing = "99999999-9999-9999-9999-999999999999"
    for method, path in [
        ("get", f"/api/crm/opportunities/{missing}"),
        ("get", f"/api/crm/opportunities/{missing}/stage-history"),
        ("patch", f"/api/crm/opportunities/{missing}"),
        ("post", f"/api/crm/opportunities/{missing}/stage"),
    ]:
        kwargs = {"json": {"to_stage": "proposal"}} if method == "post" else {}
        if method == "patch":
            kwargs = {"json": {"name": "示例科技"}}
        response = getattr(client, method)(path, **kwargs)
        assert response.status_code == 404, (method, path, response.text)
        assert response.json()["code"] == "CRM_OPPORTUNITY_NOT_FOUND"


def test_malformed_uuid_is_422(client):
    response = client.get("/api/crm/opportunities/not-a-uuid")
    assert response.status_code == 422
    assert response.json()["details"] == ["opportunity_id"]


def test_unknown_to_stage_is_422(client):
    opportunity = ready_opportunity(client)
    response = change_stage(client, opportunity["id"], "archived")
    assert response.status_code == 422
    assert response.json()["code"] == "CRM_VALIDATION_ERROR"
    assert response.json()["details"] == ["to_stage"]


def test_amount_ceiling_can_be_configured_by_env(client, monkeypatch):
    monkeypatch.setenv("CRM_AMOUNT_MAX_FEN", "1000")

    accepted = client.post("/api/crm/opportunities", json=payload(expected_first_year_amount_fen=1000))
    assert accepted.status_code == 201, accepted.text

    rejected = client.post("/api/crm/opportunities", json=payload(expected_first_year_amount_fen=1001))
    assert rejected.status_code == 422
    assert rejected.json()["details"] == ["expected_first_year_amount_fen"]
