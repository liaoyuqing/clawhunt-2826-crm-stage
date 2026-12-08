"""领域错误：统一映射为 {code, message, details} 响应体。"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any


class CrmError(Exception):
    """所有可预期业务错误的基类。"""

    status_code = 500
    code = "CRM_INTERNAL_ERROR"

    def __init__(
        self,
        message: str,
        details: Sequence[str] | dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.details: list[str] | dict[str, Any]
        if isinstance(details, dict):
            self.details = details
        else:
            self.details = list(details or [])

    def as_dict(self) -> dict[str, object]:
        return {"code": self.code, "message": self.message, "details": self.details}


class ValidationFailed(CrmError):
    status_code = 422
    code = "CRM_VALIDATION_ERROR"


class StageRequirementMissing(CrmError):
    status_code = 422
    code = "CRM_STAGE_REQUIREMENT_MISSING"


class InvalidTransition(CrmError):
    status_code = 409
    code = "CRM_STAGE_INVALID_TRANSITION"


class OpportunityNotFound(CrmError):
    status_code = 404
    code = "CRM_OPPORTUNITY_NOT_FOUND"
