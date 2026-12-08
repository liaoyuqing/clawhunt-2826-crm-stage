"""商机 HTTP 接口。"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from crm import service
from crm.db import get_session
from crm.schemas import (
    OpportunityCreate,
    OpportunityList,
    OpportunityRead,
    OpportunityUpdate,
    Stage,
    StageChangeRequest,
    StageHistoryRead,
)

router = APIRouter(prefix="/api/crm/opportunities", tags=["opportunities"])


@router.post("", response_model=OpportunityRead, status_code=status.HTTP_201_CREATED)
def create_opportunity(
    payload: OpportunityCreate,
    session: Session = Depends(get_session),
) -> OpportunityRead:
    return service.create_opportunity(session, payload)


@router.get("", response_model=OpportunityList)
def list_opportunities(
    stage: Stage | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_session),
) -> OpportunityList:
    rows, total = service.list_opportunities(session, stage=stage, limit=limit, offset=offset)
    return OpportunityList(
        items=[OpportunityRead.model_validate(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{opportunity_id}", response_model=OpportunityRead)
def get_opportunity(
    opportunity_id: UUID,
    session: Session = Depends(get_session),
) -> OpportunityRead:
    return service.get_opportunity(session, opportunity_id)


@router.patch("/{opportunity_id}", response_model=OpportunityRead)
def update_opportunity(
    opportunity_id: UUID,
    payload: OpportunityUpdate,
    session: Session = Depends(get_session),
) -> OpportunityRead:
    return service.update_opportunity(session, opportunity_id, payload)


@router.post("/{opportunity_id}/stage", response_model=OpportunityRead)
def change_stage(
    opportunity_id: UUID,
    payload: StageChangeRequest,
    session: Session = Depends(get_session),
) -> OpportunityRead:
    """阶段推进唯一入口：合法流转 200；拓扑/前置项不满足 409；准入字段缺失 422。"""
    return service.change_stage(session, opportunity_id, payload)


@router.get("/{opportunity_id}/stage-history", response_model=list[StageHistoryRead])
def list_stage_history(
    opportunity_id: UUID,
    session: Session = Depends(get_session),
) -> list[StageHistoryRead]:
    return [
        StageHistoryRead.model_validate(row)
        for row in service.list_stage_history(session, opportunity_id)
    ]
