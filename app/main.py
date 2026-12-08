"""FastAPI 应用入口：统一错误响应 + 健康检查。"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text

from crm.api.routes import router
from crm.db import engine
from crm.errors import CrmError

app = FastAPI(
    title="会员空间平台 · CRM 商机阶段接口",
    version="1.0.0",
    description="商机阶段状态机、阶段准入必填项、默认赢率与输单原因。",
)
app.include_router(router)


@app.exception_handler(CrmError)
async def handle_crm_error(request: Request, exc: CrmError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content=exc.as_dict())


@app.exception_handler(RequestValidationError)
async def handle_request_validation(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    details: list[str] = []
    for error in exc.errors():
        location = [str(part) for part in error.get("loc", ()) if part != "body"]
        field = location[-1] if location else "body"
        if field not in details:
            details.append(field)
    return JSONResponse(
        status_code=422,
        content={
            "code": "CRM_VALIDATION_ERROR",
            "message": "请求参数校验失败",
            "details": details or ["body"],
        },
    )


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/readyz")
def readyz() -> dict[str, str]:
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return {"status": "ready"}
