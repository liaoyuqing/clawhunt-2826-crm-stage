"""Pydantic v2 请求/响应模型。"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_serializer

Stage = Literal["discovery", "site_visit", "proposal", "negotiation", "won", "lost"]
SpaceType = Literal["hot_desk", "fixed_desk", "private_office", "suite"]


class OpportunityCreate(BaseModel):
    name: str
    org_id: UUID | None = None
    site_id: UUID | None = None
    expected_first_year_amount_fen: int = 0
    membership_tier: str | None = None
    space_type: SpaceType | None = None
    seats_needed: int | None = None
    area_sqm: Decimal | None = None
    expected_close_date: date | None = None
    signed_at: datetime | None = None
    created_by: str | None = None


class OpportunityUpdate(BaseModel):
    """PATCH 语义：未出现的字段保持原值，显式 null 表示清空。"""

    name: str | None = None
    expected_first_year_amount_fen: int | None = None
    membership_tier: str | None = None
    space_type: SpaceType | None = None
    seats_needed: int | None = None
    area_sqm: Decimal | None = None
    expected_close_date: date | None = None
    signed_at: datetime | None = None


class StageChangeRequest(BaseModel):
    to_stage: Stage
    lost_reason: str | None = None
    note: str | None = None
    win_probability: int | None = None
    #: 可选便利字段：转 won 时可直接带签约时间，缺省则取商机已有值或当前时间。
    signed_at: datetime | None = None


class OpportunityRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    org_id: UUID
    site_id: UUID
    name: str
    stage: Stage
    win_probability: int
    expected_first_year_amount_fen: int
    membership_tier: str | None
    space_type: SpaceType | None
    seats_needed: int | None
    area_sqm: Decimal | None
    expected_close_date: date | None
    signed_at: datetime | None
    lost_reason: str | None
    closed_at: datetime | None
    stage_changed_at: datetime
    created_at: datetime
    created_by: str
    updated_at: datetime
    deleted_at: datetime | None

    @field_serializer("area_sqm")
    def _serialize_area(self, value: Decimal | None) -> float | None:
        return None if value is None else float(value)


class StageHistoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    opportunity_id: UUID
    from_stage: Stage | None
    to_stage: Stage
    note: str | None
    win_probability: int
    created_at: datetime
    created_by: str


class OpportunityList(BaseModel):
    items: list[OpportunityRead]
    total: int
    limit: int
    offset: int
