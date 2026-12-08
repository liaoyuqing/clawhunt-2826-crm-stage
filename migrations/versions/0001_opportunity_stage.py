"""建立 CRM 商机主表与阶段流转审计表。

Revision ID: 0001_opportunity_stage
Revises:
Create Date: 2026-12-08 20:00:00
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001_opportunity_stage"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "crm_opportunity",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("site_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("stage", sa.String(length=16), nullable=False, server_default="discovery"),
        sa.Column("win_probability", sa.Integer(), nullable=False, server_default="10"),
        sa.Column(
            "expected_first_year_amount_fen",
            sa.BigInteger(),
            nullable=False,
            server_default="0",
        ),
        sa.Column("membership_tier", sa.String(length=64), nullable=True),
        sa.Column("space_type", sa.String(length=16), nullable=True),
        sa.Column("seats_needed", sa.Integer(), nullable=True),
        sa.Column("area_sqm", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("expected_close_date", sa.Date(), nullable=True),
        sa.Column("signed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lost_reason", sa.String(length=500), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "stage_changed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("created_by", sa.String(length=64), nullable=False, server_default="system"),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "stage IN ('discovery','site_visit','proposal','negotiation','won','lost')",
            name="ck_crm_opportunity_stage",
        ),
        sa.CheckConstraint(
            "win_probability BETWEEN 0 AND 100",
            name="ck_crm_opportunity_win_probability",
        ),
        sa.CheckConstraint(
            "expected_first_year_amount_fen >= 0",
            name="ck_crm_opportunity_amount",
        ),
        sa.CheckConstraint(
            "seats_needed IS NULL OR seats_needed BETWEEN 0 AND 2000",
            name="ck_crm_opportunity_seats",
        ),
        sa.CheckConstraint(
            "area_sqm IS NULL OR (area_sqm >= 0 AND area_sqm <= 100000)",
            name="ck_crm_opportunity_area",
        ),
        sa.CheckConstraint(
            "space_type IS NULL OR space_type IN ('hot_desk','fixed_desk','private_office','suite')",
            name="ck_crm_opportunity_space_type",
        ),
        sa.CheckConstraint(
            "char_length(name) BETWEEN 2 AND 100",
            name="ck_crm_opportunity_name_length",
        ),
    )
    op.create_index("ix_crm_opportunity_org_stage", "crm_opportunity", ["org_id", "stage"])
    op.create_index("ix_crm_opportunity_deleted_at", "crm_opportunity", ["deleted_at"])

    op.create_table(
        "crm_opportunity_stage_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "opportunity_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("crm_opportunity.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("from_stage", sa.String(length=16), nullable=True),
        sa.Column("to_stage", sa.String(length=16), nullable=False),
        sa.Column("note", sa.String(length=1000), nullable=True),
        sa.Column("win_probability", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("created_by", sa.String(length=64), nullable=False, server_default="system"),
        sa.CheckConstraint(
            "to_stage IN ('discovery','site_visit','proposal','negotiation','won','lost')",
            name="ck_crm_stage_history_to_stage",
        ),
    )
    op.create_index(
        "ix_crm_stage_history_opportunity",
        "crm_opportunity_stage_history",
        ["opportunity_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_crm_stage_history_opportunity", table_name="crm_opportunity_stage_history")
    op.drop_table("crm_opportunity_stage_history")
    op.drop_index("ix_crm_opportunity_deleted_at", table_name="crm_opportunity")
    op.drop_index("ix_crm_opportunity_org_stage", table_name="crm_opportunity")
    op.drop_table("crm_opportunity")
