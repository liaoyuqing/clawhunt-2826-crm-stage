"""AC2：进入 proposal/negotiation 的必填项校验，422 details 精确列出缺失字段。"""

from __future__ import annotations

import pytest

from tests.support import change_stage, create_opportunity, patch_opportunity, ready_opportunity, walk


def test_ac2_missing_membership_tier_blocks_proposal(client):
    opportunity = create_opportunity(client, expected_first_year_amount_fen=96_000_000)
    response = change_stage(client, opportunity["id"], "proposal")

    assert response.status_code == 422, response.text
    body = response.json()
    assert body["code"] == "CRM_STAGE_REQUIREMENT_MISSING"
    assert body["details"] == ["membership_tier"]
    assert "proposal" in body["message"]


def test_ac2_missing_amount_blocks_proposal(client):
    opportunity = create_opportunity(client, membership_tier="gold")
    response = change_stage(client, opportunity["id"], "proposal")

    assert response.status_code == 422
    assert response.json()["details"] == ["expected_first_year_amount_fen"]


def test_ac2_zero_amount_blocks_proposal(client):
    opportunity = create_opportunity(client, expected_first_year_amount_fen=0, membership_tier="gold")
    assert change_stage(client, opportunity["id"], "proposal").json()["details"] == [
        "expected_first_year_amount_fen"
    ]


def test_ac2_missing_fields_are_all_listed_in_fixed_order(client):
    opportunity = create_opportunity(client)
    response = change_stage(client, opportunity["id"], "proposal")

    assert response.status_code == 422
    assert response.json()["details"] == ["expected_first_year_amount_fen", "membership_tier"]


def test_ac2_requirement_failure_does_not_change_stage(client):
    opportunity = create_opportunity(client)
    assert change_stage(client, opportunity["id"], "proposal").status_code == 422

    current = client.get(f"/api/crm/opportunities/{opportunity['id']}").json()
    assert current["stage"] == "discovery"
    assert current["win_probability"] == 10
    assert current["closed_at"] is None


def test_negotiation_requires_space_type(client):
    opportunity = create_opportunity(client, expected_first_year_amount_fen=96_000_000, membership_tier="gold")
    response = change_stage(client, opportunity["id"], "negotiation")

    assert response.status_code == 422
    assert response.json()["details"] == ["space_type"]


@pytest.mark.parametrize("seats", [None, 0])
def test_hot_desk_requires_positive_seats(client, seats):
    opportunity = ready_opportunity(client, space_type="hot_desk", seats_needed=seats, area_sqm=None)
    response = change_stage(client, opportunity["id"], "negotiation")

    assert response.status_code == 422
    assert response.json()["details"] == ["seats_needed"]


def test_hot_desk_with_one_seat_passes(client):
    opportunity = ready_opportunity(client, space_type="hot_desk", seats_needed=1, area_sqm=None)
    response = change_stage(client, opportunity["id"], "negotiation")
    assert response.status_code == 200, response.text
    assert response.json()["stage"] == "negotiation"


@pytest.mark.parametrize("area", [None, 0])
def test_private_office_requires_positive_area(client, area):
    opportunity = ready_opportunity(client, space_type="private_office", area_sqm=area)
    response = change_stage(client, opportunity["id"], "negotiation")

    assert response.status_code == 422
    assert response.json()["details"] == ["area_sqm"]


def test_private_office_smallest_area_passes(client):
    opportunity = ready_opportunity(client, space_type="private_office", area_sqm=0.01)
    assert change_stage(client, opportunity["id"], "negotiation").status_code == 200


def test_won_revalidates_negotiation_requirements(client):
    opportunity = create_opportunity(client, expected_first_year_amount_fen=96_000_000, membership_tier="gold")
    walk(client, opportunity, [{"to_stage": "proposal"}])

    response = change_stage(client, opportunity["id"], "won")
    assert response.status_code == 422
    assert response.json()["details"] == ["space_type"]


def test_clearing_membership_tier_blocks_reentry_to_proposal(client):
    opportunity = ready_opportunity(client)
    walk(client, opportunity, [{"to_stage": "proposal"}])
    patch_opportunity(client, opportunity["id"], membership_tier=None)

    response = change_stage(client, opportunity["id"], "proposal")
    assert response.status_code == 409  # 同阶段先被流转规则拦截

    response = change_stage(client, opportunity["id"], "negotiation")
    assert response.status_code == 422
    assert response.json()["details"] == ["membership_tier"]
