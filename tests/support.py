"""接口测试的公共构造器（全部使用虚构数据）。"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import text

ORG_ID = "11111111-1111-1111-1111-111111111111"
SITE_ID = "22222222-2222-2222-2222-222222222222"

READY_FIELDS = {
    "expected_first_year_amount_fen": 96_000_000,
    "membership_tier": "gold",
    "space_type": "private_office",
    "area_sqm": 128.5,
}


def create_opportunity(client, **overrides):
    payload = {
        "name": "示例科技 会员空间扩租",
        "org_id": ORG_ID,
        "site_id": SITE_ID,
    }
    payload.update(overrides)
    response = client.post("/api/crm/opportunities", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def patch_opportunity(client, opportunity_id, **fields):
    response = client.patch(f"/api/crm/opportunities/{opportunity_id}", json=fields)
    assert response.status_code == 200, response.text
    return response.json()


def ready_opportunity(client, **overrides):
    """建单并补齐进入 negotiation / won 所需的全部准入字段。"""
    opportunity = create_opportunity(client)
    fields = dict(READY_FIELDS)
    fields.update(overrides)
    return patch_opportunity(client, opportunity["id"], **fields)


def change_stage(client, opportunity_id, to_stage, **extra):
    payload = {"to_stage": to_stage}
    payload.update(extra)
    return client.post(f"/api/crm/opportunities/{opportunity_id}/stage", json=payload)


def walk(client, opportunity, steps):
    """按顺序推进，逐步断言 200，返回最后一次响应体。"""
    last = opportunity
    for step in steps:
        payload = dict(step)
        target = payload.pop("to_stage")
        response = change_stage(client, opportunity["id"], target, **payload)
        assert response.status_code == 200, (target, response.text)
        last = response.json()
    return last


def age_closed_at(db, opportunity_id, delta: timedelta):
    """把 closed_at 拨回过去，模拟时间流逝（只改时间戳，不改业务数据）。"""
    db.execute(
        text(
            "UPDATE crm_opportunity "
            "SET closed_at = now() - make_interval(secs => :seconds) "
            "WHERE id = :opportunity_id"
        ),
        {"seconds": delta.total_seconds(), "opportunity_id": opportunity_id},
    )
    db.commit()


def stage_history(client, opportunity_id):
    response = client.get(f"/api/crm/opportunities/{opportunity_id}/stage-history")
    assert response.status_code == 200, response.text
    return response.json()
