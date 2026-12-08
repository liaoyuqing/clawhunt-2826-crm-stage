# 会员空间平台 · CRM 商机阶段推进服务

招商商机的阶段状态机后端：开放阶段（discovery / site_visit / proposal / negotiation）之间的推进与回退、
阶段准入必填项校验、默认赢率写入、won / lost 关单与 lost 后 90 天内重开，并记录完整流转审计。

- 技术栈：Python 3.11、FastAPI 0.115、SQLAlchemy 2.0、Alembic 1.14、PostgreSQL 16、psycopg 3
- 数据访问：同步 SQLAlchemy + psycopg3，阶段推进使用行级锁（SELECT ... FOR UPDATE）串行化同一商机
- 测试：pytest + FastAPI TestClient，直接跑在真实 PostgreSQL 16 上（不用 SQLite 替身）
- 全部示例数据为虚构数据（示例科技 / 张三），不含真实电话、邮箱与个人信息

## 1. 领域规则

### 1.1 阶段状态机

```mermaid
stateDiagram-v2
    [*] --> discovery: 创建商机（赢率 10）
    discovery --> site_visit
    discovery --> proposal
    discovery --> negotiation
    site_visit --> proposal
    site_visit --> negotiation
    proposal --> negotiation
    negotiation --> proposal: 退一级（note 必填）
    proposal --> site_visit: 退一级（note 必填）
    site_visit --> discovery: 退一级（note 必填）
    discovery --> won
    site_visit --> won
    proposal --> won
    negotiation --> won
    discovery --> lost: lost_reason 必填
    site_visit --> lost: lost_reason 必填
    proposal --> lost: lost_reason 必填
    negotiation --> lost: lost_reason 必填
    lost --> discovery: 关闭后 90 天内重开（note 必填）
    won --> [*]
    lost --> [*]
```

规则摘要：

1. 只能从 4 个开放阶段出发；向前可跳级（discovery 可直接到 negotiation），向后只能退一级，且 `note` 必填。
2. 4 个开放阶段都可转 `won` 或 `lost`；`won` 是终态，不可回退、不可改判，也不接受重复 won。
3. `lost` 关闭后 90 天内可重开为 `discovery`（`note` 必填）；超窗、缺少 `closed_at`、目标不是 discovery 都返回 409。
4. 非法流转（跳退两级、同阶段、won 后任何流转、lost 后除重开外的流转）统一 409 `CRM_STAGE_INVALID_TRANSITION`；
   退一级 / lost 重开缺 `note`、转 lost 缺 `lost_reason` 同属流转前置条件不满足，也返回 409，
   `details` 为 `{"missing": ["note"], "allowed_actions": [...]}`。

### 1.2 默认赢率

| 阶段 | discovery | site_visit | proposal | negotiation | won | lost |
| --- | --- | --- | --- | --- | --- | --- |
| win_probability | 10 | 25 | 50 | 75 | 100 | 0 |

阶段变更时按目标阶段写入默认值；开放阶段允许请求体显式传 `win_probability`（0–100 整数）覆盖；
转 `won` / `lost` 时忽略覆盖值，分别固定为 100 / 0。

### 1.3 阶段准入必填项

| 目标阶段 | 必填条件 |
| --- | --- |
| proposal / negotiation / won | `expected_first_year_amount_fen > 0` |
| proposal / negotiation / won | `membership_tier` 非空 |
| negotiation / won | `space_type` 非空 |
| negotiation / won 且 space_type 为 hot_desk / fixed_desk | `seats_needed >= 1` |
| negotiation / won 且 space_type 为 private_office / suite | `area_sqm > 0` |
准入字段缺项返回 422 `CRM_STAGE_REQUIREMENT_MISSING`，`details` 按固定顺序列出全部缺失字段：
`expected_first_year_amount_fen` → `membership_tier` → `space_type` → `seats_needed` → `area_sqm`。

流转前置项（不属于阶段准入）单独处理：转 lost 缺 `lost_reason`、退一级 / lost 重开缺 `note` 返回
409 `CRM_STAGE_INVALID_TRANSITION`，`details` 形如
`{"missing": ["note"], "allowed_actions": ["won", "lost", "proposal"]}`（negotiation 退一级示例），
便于前端提示当前可选目标。

### 1.4 字段约束

- `name`：NFKC 规范化 + 空白折叠后长度 2–100。
- `expected_first_year_amount_fen`：整数分，0 ≤ x ≤ `CRM_AMOUNT_MAX_FEN`（默认 100000000000，即 10 亿分 = 1000 万元）。
- `seats_needed`：整数 0–2000（准入阶段要求 ≥ 1）。
- `area_sqm`：0–100000，最多两位小数。
- `expected_close_date`：不晚于今天 + 2 个自然年（2 月 29 日按 2 月 28 日处理）。
- `space_type`：`hot_desk` / `fixed_desk` / `private_office` / `suite`。

## 2. 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/crm/opportunities` | 创建商机（初始 discovery，赢率 10，写一条 from=NULL 的审计） |
| GET | `/api/crm/opportunities?stage=&limit=&offset=` | 分页列表，可按阶段过滤，过滤软删除 |
| GET | `/api/crm/opportunities/{id}` | 详情 |
| PATCH | `/api/crm/opportunities/{id}` | 部分更新（仅校验传入字段） |
| POST | `/api/crm/opportunities/{id}/stage` | 阶段推进（本需求核心） |
| GET | `/api/crm/opportunities/{id}/stage-history` | 流转审计，按时间正序 |
| GET | `/healthz`、`/readyz` | 存活 / 就绪（就绪检查真实 SELECT 1） |

阶段推进请求体：

```json
{
  "to_stage": "negotiation",
  "note": "可选：退一级与 lost 重开时必填，写入审计",
  "lost_reason": "可选：转 lost 时必填",
  "win_probability": 75,
  "signed_at": "2026-12-01T10:00:00Z"
}
```

错误响应统一为扁平结构（不嵌套 `detail` / `error`）：

```json
{ "code": "CRM_STAGE_REQUIREMENT_MISSING", "message": "阶段准入字段缺失", "details": ["membership_tier"] }
```

| code | HTTP | 场景 |
| --- | --- | --- |
| CRM_VALIDATION_ERROR | 422 | 字段格式 / 枚举 / 范围 / 未知阶段 / 空 PATCH |
| CRM_STAGE_REQUIREMENT_MISSING | 422 | 目标阶段准入字段缺失（details 为字段名列表） |
| CRM_STAGE_INVALID_TRANSITION | 409 | 非法流转、won 终态、lost 超窗、同阶段、缺 note / lost_reason（details 含 missing 与 allowed_actions） |
| CRM_OPPORTUNITY_NOT_FOUND | 404 | 商机不存在或已软删除 |

### 2.1 关于 signed_at（与需求的差异说明）

原始需求把「won 必填金额 / 签约日期」列在验收说明里，但接口入参只定义了 `to_stage / lost_reason / note / win_probability`，
且金额在 proposal 准入时已经强制 > 0。本实现的处理是：**转 won 不因缺少 signed_at 拒绝**，而是按
「请求体显式 signed_at → 商机已有 signed_at → 服务端当前时间」的顺序补齐签约时间，保证 won 记录一定有签约时间；
同时 won 会重新校验金额、membership_tier、space_type、座位/面积，避免绕过准入。

## 3. 从零复现

### 3.1 依赖

- Python 3.11（开发与实测：3.11.16）
- PostgreSQL 16（开发与实测：16.16；只需要标准 contrib 之外的内置能力，无 pg_trgm / pgvector 依赖）
- 依赖版本已锁定：`requirements.txt`（运行时）、`requirements-dev.txt`（测试）

### 3.2 起数据库

任选一种：

```bash
# A. Docker（compose.yml 只暴露数据库端口，口令由环境变量注入）
POSTGRES_PASSWORD=<本地口令> docker compose up -d db

# B. 已有 PostgreSQL 16：创建角色与两个库（开发库 + 测试库）
createuser --login --createdb crm_app
createdb -O crm_app crm_stage
createdb -O crm_app crm_stage_test
```

### 3.3 安装与迁移

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt

export DATABASE_URL="postgresql+psycopg://crm_app:<本地口令>@localhost:5432/crm_stage"
alembic upgrade head
```

### 3.4 启动与冒烟

```bash
uvicorn app.main:app --host localhost --port 8000
# 另一个终端：走一遍「创建 → 跳级 proposal → negotiation → lost → 90 天内重开」全链路
python scripts/smoke_demo.py --base-url http://localhost:8000
```

### 3.5 测试（真实 PostgreSQL 16）

```bash
export TEST_DATABASE_URL="postgresql+psycopg://crm_app:<本地口令>@localhost:5432/crm_stage_test"
pytest -q
```

测试会话启动时会重建 `public` schema 并执行 `alembic upgrade head`，每个用例前 TRUNCATE 业务表，
因此可重复执行、不依赖上一次的残留数据；`TEST_DATABASE_URL` 未设置时默认连本机 `crm_stage_test`。

### 3.6 离线自检与 CI

不连数据库也能验证核心判据（状态机、准入、字段边界）：

```bash
python scripts/offline_selfcheck.py
```

脚本只 import `crm/state/opportunity.py` 与 `crm/validation.py`，不读 `DATABASE_URL`，输出
`OFFLINE SELFCHECK PASS` 并以 0 退出；任一边界被改坏则非 0 退出。

`.github/workflows/ci.yml` 有两个 job：`offline`（无服务，跑上面的脚本）与
`integration`（`postgres:16` + `redis:7`，先 `alembic upgrade head` 再 `pytest -q`）。
离线自检与真实库 pytest 定位不同：前者保证纯规则可快速回归，后者证明迁移、行锁、审计与 HTTP 行为。

## 4. 关键实现位置

| 文件 | 职责 |
| --- | --- |
| `crm/state/opportunity.py` | 纯函数状态机：`plan_stage_change`、`missing_admission_fields`、默认赢率、90 天窗口 |
| `crm/validation.py` | 名称规范化、金额/座位/面积/日期校验 |
| `crm/service.py` | 事务、行锁、审计写入、软删除过滤 |
| `crm/errors.py` | 领域异常与统一错误体 |
| `crm/api/routes.py` | HTTP 层（422/409/404 映射） |
| `migrations/versions/0001_opportunity_stage.py` | 建表、CHECK 约束、索引 |
| `tests/` | 状态机单测 + 接口参数化测试 + 迁移一致性测试 |

## 5. 设计取舍

1. **校验顺序**：先判拓扑（409），再判流转前置项（note / lost_reason，409），最后判阶段准入（422），
   保证同一请求只返回一个最相关的错误码，且失败不产生任何写入。
2. **审计独立成表**：`note` 只存审计表，商机主表不冗余；创建时写一条 `from_stage=NULL → discovery`。
3. **时间**：全部使用带时区 UTC 存储；请求体 naive `signed_at` 按 UTC 解释；返回 ISO8601。
4. **并发**：推进前 `SELECT ... FOR UPDATE` 锁行，避免两个请求同时把同一商机推到不同阶段；
   审计与主表更新在同一事务提交。
5. **数据库兜底**：阶段枚举、赢率 0–100、金额非负、座位/面积范围、名称长度均有 CHECK 约束，
   应用层校验之外再由数据库拦截脏数据。

## 6. 已知限制

- 未实现鉴权与租户隔离：`org_id` / `site_id` 仅作为数据字段保存，接口不校验调用者归属（需求未定义鉴权）。
- 未实现乐观锁 / ETag；并发安全依赖数据库行锁。
- lost 重开窗口按 `closed_at` 精确到秒计算 90×24 小时，不按自然日；需求未明确自然日口径。
- 未提供删除接口；`deleted_at` 字段为后续软删除预留，当前无写入入口。
- `CRM_AMOUNT_MAX_FEN` 变更只影响之后的写入，不会回溯校验存量数据。
- 未做压测；行锁在极端热点商机上会串行化请求。

## 7. 测试数据声明

仓库内所有组织名、商机名、联系人、金额均为虚构示例（示例科技、张三），不包含任何真实个人信息；
数据库口令一律通过环境变量注入，不写入仓库。
