"""商机阶段流转表与准入规则。

本模块只做纯计算：不访问数据库、不依赖 FastAPI，便于用参数化单元测试穷举所有流转。

阶段图（→ 表示允许，⤴ 表示可跳级）：

    discovery → site_visit → proposal → negotiation → won
        ↖________⤴________⤴________⤴________↙
    任一开放阶段 → lost；lost 在关闭后 90 天内可重开为 discovery。
    开放阶段向后只允许退一级且 note 必填；won 为终态。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from crm.errors import InvalidTransition, StageRequirementMissing, ValidationFailed

STAGES: tuple[str, ...] = ("discovery", "site_visit", "proposal", "negotiation", "won", "lost")
OPEN_STAGES: tuple[str, ...] = ("discovery", "site_visit", "proposal", "negotiation")
CLOSED_STAGES: tuple[str, ...] = ("won", "lost")

OPEN_STAGE_ORDER: dict[str, int] = {
    "discovery": 0,
    "site_visit": 1,
    "proposal": 2,
    "negotiation": 3,
}

#: 切换阶段时写入的默认赢率（百分比整数）。
DEFAULT_WIN_PROBABILITY: dict[str, int] = {
    "discovery": 10,
    "site_visit": 25,
    "proposal": 50,
    "negotiation": 75,
    "won": 100,
    "lost": 0,
}

#: lost 关闭后允许重开的时间窗（90 天，按 closed_at 精确到秒计算）。
LOST_REOPEN_WINDOW = timedelta(days=90)

#: 字段规范化顺序，供 details 输出稳定排序。
ADMISSION_FIELD_ORDER: tuple[str, ...] = (
    "expected_first_year_amount_fen",
    "membership_tier",
    "space_type",
    "seats_needed",
    "area_sqm",
)

DESK_SPACE_TYPES: frozenset[str] = frozenset({"hot_desk", "fixed_desk"})
ROOM_SPACE_TYPES: frozenset[str] = frozenset({"private_office", "suite"})


@dataclass(frozen=True)
class StageChangePlan:
    """一次合法流转要落到商机行上的字段变更。"""

    to_stage: str
    win_probability: int
    stage_changed_at: datetime
    closed_at: datetime | None = None
    clear_closed_at: bool = False
    clear_lost_reason: bool = False
    lost_reason: str | None = None
    signed_at: datetime | None = None
    note: str | None = None


def _has_text(value: Any) -> bool:
    return value is not None and str(value).strip() != ""


def missing_admission_fields(target_stage: str, opportunity: Mapping[str, Any]) -> list[str]:
    """返回进入 target_stage 仍缺失的字段名（按 ADMISSION_FIELD_ORDER 稳定排序）。

    proposal 起要求首年金额 > 0 且会员等级非空；negotiation / won 在此基础上
    还要求空间类型，并按空间类型分别要求工位数量或面积。跳级进入 negotiation /
    won 时同样要满足全部前置阶段条件。
    """
    missing: list[str] = []
    if target_stage in ("proposal", "negotiation", "won"):
        amount = opportunity.get("expected_first_year_amount_fen") or 0
        if amount <= 0:
            missing.append("expected_first_year_amount_fen")
        if not _has_text(opportunity.get("membership_tier")):
            missing.append("membership_tier")
    if target_stage in ("negotiation", "won"):
        space_type = opportunity.get("space_type")
        if not _has_text(space_type):
            missing.append("space_type")
        elif space_type in DESK_SPACE_TYPES:
            seats = opportunity.get("seats_needed")
            if seats is None or int(seats) < 1:
                missing.append("seats_needed")
        elif space_type in ROOM_SPACE_TYPES:
            area = opportunity.get("area_sqm")
            if area is None or Decimal(str(area)) <= 0:
                missing.append("area_sqm")
    order = {name: index for index, name in enumerate(ADMISSION_FIELD_ORDER)}
    return sorted(missing, key=lambda name: order[name])


def _validate_probability_override(win_probability: int | None) -> None:
    if win_probability is None:
        return
    if isinstance(win_probability, bool) or not isinstance(win_probability, int):
        raise ValidationFailed("win_probability 必须是 0–100 的整数", ["win_probability"])
    if not 0 <= win_probability <= 100:
        raise ValidationFailed("win_probability 必须在 0–100 之间", ["win_probability"])


def allowed_actions(
    current_stage: str,
    opportunity: Mapping[str, Any],
    now: datetime,
) -> list[str]:
    """当前阶段在拓扑上允许的目标阶段（不判断准入字段是否齐全）。"""
    if current_stage == "won":
        return []
    if current_stage == "lost":
        closed_at = opportunity.get("closed_at")
        if closed_at is None or now - closed_at > LOST_REOPEN_WINDOW:
            return []
        return ["discovery"]
    order = OPEN_STAGE_ORDER[current_stage]
    actions = list(OPEN_STAGES[order + 1 :]) + ["won", "lost"]
    if order > 0:
        actions.append(OPEN_STAGES[order - 1])
    return actions


def _invalid(
    message: str,
    *,
    current_stage: str,
    opportunity: Mapping[str, Any],
    now: datetime,
    missing: list[str] | None = None,
) -> InvalidTransition:
    """构造 409 流转错误：details 同时给出缺失前置项与当前允许目标。"""
    return InvalidTransition(
        message,
        {
            "missing": list(missing or []),
            "allowed_actions": allowed_actions(current_stage, opportunity, now),
        },
    )


def _open_stage_probability(target_stage: str, override: int | None) -> int:
    return DEFAULT_WIN_PROBABILITY[target_stage] if override is None else override


def plan_stage_change(
    *,
    current_stage: str,
    to_stage: str,
    note: str | None,
    lost_reason: str | None,
    win_probability: int | None,
    opportunity: Mapping[str, Any],
    now: datetime,
    signed_at: datetime | None = None,
) -> StageChangePlan:
    """校验一次阶段推进并给出落库计划；非法流转抛 InvalidTransition(409)。

    校验顺序（决定同一请求同时违反多条规则时返回哪个错误）：
    1) 流转拓扑（终态、同阶段、后退超过一级、lost 超期）→ 409；
    2) 该次流转的输入必填（退出/重开 note、转 lost 的 lost_reason）→ 409，
       details 为 {"missing": [...], "allowed_actions": [...]}；
    3) 目标阶段的准入字段 → 422，details 按固定顺序列出全部缺失字段。
    """
    if to_stage not in STAGES:
        raise ValidationFailed("to_stage 不是合法阶段", ["to_stage"])
    if current_stage not in STAGES:
        raise ValidationFailed("商机当前阶段数据非法", ["stage"])

    _validate_probability_override(win_probability)

    if current_stage == to_stage:
        raise _invalid(
            f"商机已处于 {to_stage} 阶段，无需重复推进",
            current_stage=current_stage,
            opportunity=opportunity,
            now=now,
        )

    if current_stage == "won":
        raise _invalid(
            "won 为终态，不可回退或改判",
            current_stage=current_stage,
            opportunity=opportunity,
            now=now,
        )

    if current_stage == "lost":
        if to_stage != "discovery":
            raise _invalid(
                "lost 只能重开为 discovery",
                current_stage=current_stage,
                opportunity=opportunity,
                now=now,
            )
        closed_at = opportunity.get("closed_at")
        if closed_at is None:
            raise _invalid(
                "lost 商机缺少 closed_at，无法判断重开窗口",
                current_stage=current_stage,
                opportunity=opportunity,
                now=now,
            )
        age = now - closed_at
        if age > LOST_REOPEN_WINDOW:
            raise _invalid(
                "lost 关闭已超过 90 天，不能重开",
                current_stage=current_stage,
                opportunity=opportunity,
                now=now,
            )
        if not _has_text(note):
            raise _invalid(
                "重开 lost 商机必须填写 note",
                current_stage=current_stage,
                opportunity=opportunity,
                now=now,
                missing=["note"],
            )
        return StageChangePlan(
            to_stage="discovery",
            win_probability=_open_stage_probability("discovery", win_probability),
            stage_changed_at=now,
            clear_closed_at=True,
            clear_lost_reason=True,
            note=note,
        )

    if to_stage == "lost":
        reason = lost_reason.strip() if isinstance(lost_reason, str) else None
        if not reason:
            raise _invalid(
                "转为 lost 必须填写 lost_reason",
                current_stage=current_stage,
                opportunity=opportunity,
                now=now,
                missing=["lost_reason"],
            )
        return StageChangePlan(
            to_stage="lost",
            win_probability=0,
            stage_changed_at=now,
            closed_at=now,
            lost_reason=reason,
            note=note,
        )

    if to_stage == "won":
        missing = missing_admission_fields("won", opportunity)
        if missing:
            raise StageRequirementMissing("进入 won 前必填项缺失", missing)
        return StageChangePlan(
            to_stage="won",
            win_probability=100,
            stage_changed_at=now,
            closed_at=now,
            signed_at=signed_at or opportunity.get("signed_at") or now,
            note=note,
        )

    # 以下为目标为开放阶段：向前可跳级，向后只能退一级且 note 必填。
    delta = OPEN_STAGE_ORDER[to_stage] - OPEN_STAGE_ORDER[current_stage]
    if delta < 0:
        if delta != -1:
            raise _invalid(
                "开放阶段只能后退一级，不能跨级回退",
                current_stage=current_stage,
                opportunity=opportunity,
                now=now,
            )
        if not _has_text(note):
            raise _invalid(
                "阶段后退必须填写 note",
                current_stage=current_stage,
                opportunity=opportunity,
                now=now,
                missing=["note"],
            )

    missing = missing_admission_fields(to_stage, opportunity)
    if missing:
        raise StageRequirementMissing(f"进入 {to_stage} 前必填项缺失", missing)

    return StageChangePlan(
        to_stage=to_stage,
        win_probability=_open_stage_probability(to_stage, win_probability),
        stage_changed_at=now,
        note=note,
    )
