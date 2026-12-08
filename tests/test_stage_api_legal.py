"""AC1（合法）：≥8 条参数化用例，覆盖跳级、连续推进、退一级、终态与重开。"""

from __future__ import annotations

import pytest

from tests.support import change_stage, ready_opportunity, stage_history, walk

#: 每条用例 = 依次请求的 {to_stage, ...} 列表；末项为最终阶段与期望赢率。
LEGAL_PATHS = [
    ([{"to_stage": "site_visit"}], "site_visit", 25),
    ([{"to_stage": "proposal"}], "proposal", 50),
    ([{"to_stage": "negotiation"}], "negotiation", 75),
    ([{"to_stage": "site_visit"}, {"to_stage": "proposal"}], "proposal", 50),
    ([{"to_stage": "site_visit"}, {"to_stage": "negotiation"}], "negotiation", 75),
    ([{"to_stage": "proposal"}, {"to_stage": "negotiation"}], "negotiation", 75),
    (
        [
            {"to_stage": "proposal"},
            {"to_stage": "negotiation"},
            {"to_stage": "proposal", "note": "客户要求回退补充方案"},
        ],
        "proposal",
        50,
    ),
    ([{"to_stage": "proposal"}, {"to_stage": "site_visit", "note": "客户改期复勘"}], "site_visit", 25),
    ([{"to_stage": "proposal"}, {"to_stage": "negotiation"}, {"to_stage": "won"}], "won", 100),
    ([{"to_stage": "negotiation"}, {"to_stage": "won"}], "won", 100),
    ([{"to_stage": "negotiation"}, {"to_stage": "lost", "lost_reason": "预算冻结"}], "lost", 0),
    (
        [
            {"to_stage": "proposal"},
            {"to_stage": "lost", "lost_reason": "预算冻结"},
            {"to_stage": "discovery", "note": "客户重新立项"},
        ],
        "discovery",
        10,
    ),
]


@pytest.mark.parametrize("steps,expected_stage,expected_probability", LEGAL_PATHS)
def test_legal_paths(client, steps, expected_stage, expected_probability):
    opportunity = ready_opportunity(client)
    created_at = opportunity["stage_changed_at"]
    final = walk(client, opportunity, steps)

    assert final["stage"] == expected_stage
    assert final["win_probability"] == expected_probability
    assert final["stage_changed_at"] >= created_at

    if expected_stage == "won":
        assert final["closed_at"] is not None
        assert final["signed_at"] is not None
        assert final["lost_reason"] is None
    elif expected_stage == "lost":
        assert final["closed_at"] is not None
        assert final["lost_reason"] == "预算冻结"
        assert final["signed_at"] is None
    elif steps and steps[-1]["to_stage"] == "discovery":
        assert final["closed_at"] is None
        assert final["lost_reason"] is None
    else:
        assert final["closed_at"] is None


def test_legal_paths_are_audited_with_note(client):
    opportunity = ready_opportunity(client)
    walk(
        client,
        opportunity,
        [
            {"to_stage": "proposal"},
            {"to_stage": "negotiation"},
            {"to_stage": "proposal", "note": "客户要求回退补充方案"},
        ],
    )

    history = stage_history(client, opportunity["id"])
    assert [item["to_stage"] for item in history] == [
        "discovery",
        "proposal",
        "negotiation",
        "proposal",
    ]
    assert [item["from_stage"] for item in history] == [None, "discovery", "proposal", "negotiation"]
    assert history[0]["note"] is None
    assert history[-1]["note"] == "客户要求回退补充方案"
    assert history[-1]["win_probability"] == 50


def test_skip_forward_writes_probability_and_single_history_row(client):
    opportunity = ready_opportunity(client)
    response = change_stage(client, opportunity["id"], "negotiation")
    assert response.status_code == 200
    body = response.json()
    assert body["stage"] == "negotiation"
    assert body["win_probability"] == 75

    history = stage_history(client, opportunity["id"])
    assert len(history) == 2
    assert history[1]["from_stage"] == "discovery"
    assert history[1]["to_stage"] == "negotiation"
    assert history[1]["note"] is None
