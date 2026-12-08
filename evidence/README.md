# 证据文件说明

本目录只保留可复跑的测试与冒烟输出摘要；不含任何凭据、真实个人信息或本机绝对路径。

| 文件 | 生成方式 |
| --- | --- |
| `logs/pytest.txt` | `pytest -q`（真实 PostgreSQL 16，测试库 `crm_stage_test`） |
| `logs/smoke.txt` | 启动 `uvicorn app.main:app` 后执行 `python scripts/smoke_demo.py` |
| `logs/ac_probe.txt` | 对运行中的服务发起 AC2 / AC3 请求得到的原始 HTTP 响应 |
| `logs/migration.txt` | 在空库上执行 `alembic upgrade head` 与 `alembic current` 的输出 |

重新生成：按 README 第 3 节准备数据库与依赖后，依次执行对应命令即可。
