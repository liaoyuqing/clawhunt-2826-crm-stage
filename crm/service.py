"""商机应用服务：创建、更新、阶段推进与审计。"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from crm import validation
from crm.errors import OpportunityNotFound, ValidationFailed
from crm.models import Opportunity, OpportunityStageHistory
from crm.schemas import OpportunityCreate, OpportunityUpdate, StageChangeRequest
from crm.state.opportunity import DEFAULT_WIN_PROBABILITY, StageChangePlan, plan_stage_change

#: 未显式传组织/站点时使用的演示用固定 UUID（虚构数据，非真实企业）。
DEMO_ORG_ID = uuid.UUID("11111111-1111-1111-1111-111111111111")
DEMO_SITE_ID = uuid.UUID("22222222-2222-2222-2222-222222222222")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ensure_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _actor(raw: str | None) -> str:
    value = validation.normalize_optional_text(raw, field="created_by", max_length=64)
    return value or "system"


def _snapshot(opportunity: Opportunity) -> dict[str, Any]:
    return {
        "expected_first_year_amount_fen": opportunity.expected_first_year_amount_fen,
        "membership_tier": opportunity.membership_tier,
        "space_type": opportunity.space_type,
        "seats_needed": opportunity.seats_needed,
        "area_sqm": opportunity.area_sqm,
        "closed_at": opportunity.closed_at,
        "signed_at": opportunity.signed_at,
    }


def _get_locked(session: Session, opportunity_id: uuid.UUID) -> Opportunity:
    opportunity = session.get(
        Opportunity,
        opportunity_id,
        with_for_update=True,
        populate_existing=True,
    )
    if opportunity is None or opportunity.deleted_at is not None:
        raise OpportunityNotFound(f"商机 {opportunity_id} 不存在或已删除")
    return opportunity


def create_opportunity(
    session: Session,
    payload: OpportunityCreate,
    *,
    actor: str | None = None,
) -> Opportunity:
    name = validation.normalize_name(payload.name)
    amount = validation.validate_amount_fen(payload.expected_first_year_amount_fen)
    tier = validation.normalize_optional_text(
        payload.membership_tier, field="membership_tier", max_length=64
    )
    seats = validation.validate_seats(payload.seats_needed)
    area = validation.validate_area(payload.area_sqm)
    close_date = validation.validate_expected_close_date(payload.expected_close_date)
    now = utcnow()
    opportunity = Opportunity(
        org_id=payload.org_id or DEMO_ORG_ID,
        site_id=payload.site_id or DEMO_SITE_ID,
        name=name,
        stage="discovery",
        win_probability=DEFAULT_WIN_PROBABILITY["discovery"],
        expected_first_year_amount_fen=amount,
        membership_tier=tier,
        space_type=payload.space_type,
        seats_needed=seats,
        area_sqm=area,
        expected_close_date=close_date,
        signed_at=ensure_utc(payload.signed_at),
        closed_at=None,
        lost_reason=None,
        stage_changed_at=now,
        created_at=now,
        updated_at=now,
        created_by=_actor(actor or payload.created_by),
    )
    session.add(opportunity)
    session.flush()
    session.add(
        OpportunityStageHistory(
            opportunity_id=opportunity.id,
            from_stage=None,
            to_stage="discovery",
            note=None,
            win_probability=opportunity.win_probability,
            created_at=now,
            created_by=opportunity.created_by,
        )
    )
    session.commit()
    session.refresh(opportunity)
    return opportunity


def update_opportunity(
    session: Session,
    opportunity_id: uuid.UUID,
    payload: OpportunityUpdate,
    *,
    actor: str | None = None,
) -> Opportunity:
    opportunity = _get_locked(session, opportunity_id)
    data = payload.model_dump(exclude_unset=True)
    updates: dict[str, Any] = {}

    if "name" in data:
        updates["name"] = validation.normalize_name(data["name"])
    if "expected_first_year_amount_fen" in data:
        updates["expected_first_year_amount_fen"] = validation.validate_amount_fen(
            data["expected_first_year_amount_fen"]
        )
    if "membership_tier" in data:
        updates["membership_tier"] = validation.normalize_optional_text(
            data["membership_tier"], field="membership_tier", max_length=64
        )
    if "space_type" in data:
        updates["space_type"] = data["space_type"]
    if "seats_needed" in data:
        updates["seats_needed"] = validation.validate_seats(data["seats_needed"])
    if "area_sqm" in data:
        updates["area_sqm"] = validation.validate_area(data["area_sqm"])
    if "expected_close_date" in data:
        updates["expected_close_date"] = validation.validate_expected_close_date(
            data["expected_close_date"]
        )
    if "signed_at" in data:
        updates["signed_at"] = ensure_utc(data["signed_at"])

    if not updates:
        raise ValidationFailed("请求未包含任何可更新字段", ["body"])

    for field_name, value in updates.items():
        setattr(opportunity, field_name, value)
    opportunity.updated_at = utcnow()
    session.commit()
    session.refresh(opportunity)
    return opportunity


def get_opportunity(
    session: Session,
    opportunity_id: uuid.UUID,
    *,
    for_update: bool = False,
) -> Opportunity:
    opportunity = session.get(
        Opportunity,
        opportunity_id,
        with_for_update=for_update,
        populate_existing=for_update,
    )
    if opportunity is None or opportunity.deleted_at is not None:
        raise OpportunityNotFound(f"商机 {opportunity_id} 不存在或已删除")
    return opportunity


def list_opportunities(
    session: Session,
    *,
    stage: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[Opportunity], int]:
    conditions = [Opportunity.deleted_at.is_(None)]
    if stage is not None:
        conditions.append(Opportunity.stage == stage)
    total = session.scalar(select(func.count()).select_from(Opportunity).where(*conditions)) or 0
    rows = session.scalars(
        select(Opportunity)
        .where(*conditions)
        .order_by(Opportunity.created_at.desc(), Opportunity.id)
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), int(total)


def change_stage(
    session: Session,
    opportunity_id: uuid.UUID,
    payload: StageChangeRequest,
    *,
    actor: str | None = None,
) -> Opportunity:
    """推进阶段：行级锁串行化同一商机的并发推进，成功后写一条审计记录。"""
    opportunity = _get_locked(session, opportunity_id)
    now = utcnow()
    note = validation.normalize_optional_text(payload.note, field="note", max_length=1000)
    lost_reason = validation.normalize_optional_text(
        payload.lost_reason, field="lost_reason", max_length=500
    )
    plan: StageChangePlan = plan_stage_change(
        current_stage=opportunity.stage,
        to_stage=payload.to_stage,
        note=note,
        lost_reason=lost_reason,
        win_probability=payload.win_probability,
        opportunity=_snapshot(opportunity),
        now=now,
        signed_at=ensure_utc(payload.signed_at),
    )
    from_stage = opportunity.stage
    opportunity.stage = plan.to_stage
    opportunity.win_probability = plan.win_probability
    opportunity.stage_changed_at = plan.stage_changed_at
    opportunity.updated_at = plan.stage_changed_at
    if plan.clear_closed_at:
        opportunity.closed_at = None
    elif plan.closed_at is not None:
        opportunity.closed_at = plan.closed_at
    if plan.clear_lost_reason:
        opportunity.lost_reason = None
    elif plan.lost_reason is not None:
        opportunity.lost_reason = plan.lost_reason
    if plan.signed_at is not None:
        opportunity.signed_at = plan.signed_at
    session.add(
        OpportunityStageHistory(
            opportunity_id=opportunity.id,
            from_stage=from_stage,
            to_stage=plan.to_stage,
            note=plan.note,
            win_probability=plan.win_probability,
            created_at=plan.stage_changed_at,
            created_by=opportunity.created_by,
        )
    )
    session.commit()
    session.refresh(opportunity)
    return opportunity


def list_stage_history(
    session: Session,
    opportunity_id: uuid.UUID,
) -> list[OpportunityStageHistory]:
    get_opportunity(session, opportunity_id)
    rows = session.scalars(
        select(OpportunityStageHistory)
        .where(OpportunityStageHistory.opportunity_id == opportunity_id)
        .order_by(OpportunityStageHistory.created_at, OpportunityStageHistory.id)
    ).all()
    return list(rows)
