"""全链路冒烟：创建 → 跳级 proposal → negotiation → lost → 90 天内重开 discovery。

用法（服务已启动）：
    python scripts/smoke_demo.py --base-url http://localhost:8000
"""

from __future__ import annotations

import argparse
import sys
import uuid

import httpx

ORG_ID = "11111111-1111-1111-1111-111111111111"
SITE_ID = "22222222-2222-2222-2222-222222222222"


def check(response: httpx.Response, expected_status: int, label: str) -> dict:
    if response.status_code != expected_status:
        print(f"[FAIL] {label}: HTTP {response.status_code} != {expected_status}")
        print(response.text)
        sys.exit(1)
    body = response.json()
    if isinstance(body, list):
        print(f"[ OK ] {label}: HTTP {expected_status} items={len(body)}")
        return body
    print(f"[ OK ] {label}: HTTP {expected_status} "
          f"stage={body.get('stage')} win={body.get('win_probability')}")
    return body


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8000")
    args = parser.parse_args()
    prefix = "/api/crm/opportunities"

    with httpx.Client(base_url=args.base_url, timeout=10.0) as client:
        created = check(
            client.post(prefix, json={"name": f"示例科技 扩租-{uuid.uuid4().hex[:6]}",
                                     "org_id": ORG_ID, "site_id": SITE_ID}),
            201,
            "创建商机",
        )
        opportunity_id = created["id"]
        assert created["stage"] == "discovery" and created["win_probability"] == 10

        ready = check(
            client.patch(f"{prefix}/{opportunity_id}", json={
                "expected_first_year_amount_fen": 96_000_000,
                "membership_tier": "gold",
                "space_type": "private_office",
                "area_sqm": 128.5,
                "expected_close_date": "2027-03-31",
            }),
            200,
            "补齐准入字段",
        )
        assert ready["membership_tier"] == "gold"

        proposal = check(
            client.post(f"{prefix}/{opportunity_id}/stage", json={"to_stage": "proposal"}),
            200,
            "discovery 跳级 proposal",
        )
        assert proposal["win_probability"] == 50

        negotiation = check(
            client.post(f"{prefix}/{opportunity_id}/stage", json={"to_stage": "negotiation", "win_probability": 80}),
            200,
            "proposal → negotiation（覆盖赢率 80）",
        )
        assert negotiation["win_probability"] == 80

        blocked = client.post(
            f"{prefix}/{opportunity_id}/stage", json={"to_stage": "lost"}
        )
        check(blocked, 409, "lost 缺少 lost_reason 被拒绝")
        assert blocked.json()["details"] == {
            "missing": ["lost_reason"],
            "allowed_actions": ["won", "lost", "proposal"],
        }

        lost = check(
            client.post(f"{prefix}/{opportunity_id}/stage",
                        json={"to_stage": "lost", "lost_reason": "预算冻结"}),
            200,
            "negotiation → lost",
        )
        assert lost["win_probability"] == 0 and lost["closed_at"] is not None

        reopened = check(
            client.post(f"{prefix}/{opportunity_id}/stage",
                        json={"to_stage": "discovery", "note": "客户重新立项"}),
            200,
            "lost 90 天内重开 discovery",
        )
        assert reopened["closed_at"] is None and reopened["lost_reason"] is None
        assert reopened["win_probability"] == 10

        history = client.get(f"{prefix}/{opportunity_id}/stage-history")
        check(history, 200, "读取流转审计")
        stages = [item["to_stage"] for item in history.json()]
        assert stages == ["discovery", "proposal", "negotiation", "lost", "discovery"], stages
        print("[ OK ] 审计序列:", " → ".join(stages))

    print("SMOKE PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
