"""SQLAlchemy 2.0 模型：商机主表 + 阶段流转审计表（均含统一业务字段）。"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Opportunity(Base):
    """招商商机。金额单位为分；stage 只允许 6 个枚举值。"""

    __tablename__ = "crm_opportunity"
    __table_args__ = (
        CheckConstraint(
            "stage IN ('discovery','site_visit','proposal','negotiation','won','lost')",
            name="ck_crm_opportunity_stage",
        ),
        CheckConstraint("win_probability BETWEEN 0 AND 100", name="ck_crm_opportunity_win_probability"),
        CheckConstraint("expected_first_year_amount_fen >= 0", name="ck_crm_opportunity_amount"),
        CheckConstraint(
            "seats_needed IS NULL OR seats_needed BETWEEN 0 AND 2000",
            name="ck_crm_opportunity_seats",
        ),
        CheckConstraint(
            "area_sqm IS NULL OR (area_sqm >= 0 AND area_sqm <= 100000)",
            name="ck_crm_opportunity_area",
        ),
        CheckConstraint(
            "space_type IS NULL OR space_type IN ('hot_desk','fixed_desk','private_office','suite')",
            name="ck_crm_opportunity_space_type",
        ),
        CheckConstraint("char_length(name) BETWEEN 2 AND 100", name="ck_crm_opportunity_name_length"),
        Index("ix_crm_opportunity_org_stage", "org_id", "stage"),
        Index("ix_crm_opportunity_deleted_at", "deleted_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    stage: Mapped[str] = mapped_column(String(16), nullable=False, default="discovery")
    win_probability: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    expected_first_year_amount_fen: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    membership_tier: Mapped[str | None] = mapped_column(String(64))
    space_type: Mapped[str | None] = mapped_column(String(16))
    seats_needed: Mapped[int | None] = mapped_column(Integer)
    area_sqm: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    expected_close_date: Mapped[date | None] = mapped_column(Date)
    signed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lost_reason: Mapped[str | None] = mapped_column(String(500))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stage_changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OpportunityStageHistory(Base):
    """阶段流转审计：每次成功推进写入一行，note 只在这里留存。"""

    __tablename__ = "crm_opportunity_stage_history"
    __table_args__ = (
        CheckConstraint(
            "to_stage IN ('discovery','site_visit','proposal','negotiation','won','lost')",
            name="ck_crm_stage_history_to_stage",
        ),
        Index("ix_crm_stage_history_opportunity", "opportunity_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    opportunity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crm_opportunity.id", ondelete="CASCADE"),
        nullable=False,
    )
    from_stage: Mapped[str | None] = mapped_column(String(16))
    to_stage: Mapped[str] = mapped_column(String(16), nullable=False)
    note: Mapped[str | None] = mapped_column(String(1000))
    win_probability: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
