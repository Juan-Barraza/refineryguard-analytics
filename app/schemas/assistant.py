"""Structured request and response for the explanation service."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Source = Literal["unknown", "demo", "invented", "challenge"]
ReasonCode = Literal[
    "POSITION_ABOVE_PP", "REORDER_POINT_REACHED", "OPEN_ORDER_LATE",
    "PROJECTED_SHORTAGE", "POLICY_CHANGE", "NO_FEASIBLE_POLICY", "PLAN_GAP",
    "PLAN_DEADLINE_PASSED", "CANCELLED_PLAN_LINKED_ORDER", "NO_PLAN_ACTION",
    "NO_POLICY_ACTION", "NO_DEMAND_HISTORY",
]
Unit = Annotated[int, Field(ge=0, le=10**12, strict=True)]
Probability = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False, strict=True)]


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence_id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_.:-]+$")
    code: str | None = Field(default=None, max_length=80)
    stock: Unit | None = None
    pp: Unit | None = None
    sm: Unit | None = None
    qty: Unit | None = None
    p_shortage: Probability | None = None
    reason_codes: list[ReasonCode] = Field(default_factory=list, max_length=12)
    source: Source = "unknown"


class AssistantRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"]
    request_id: str = Field(min_length=1, max_length=80)
    question: str = Field(min_length=1, max_length=1_000)
    context: list[Evidence] = Field(min_length=1, max_length=16)
    source: Source = "unknown"


class AssistantResponse(BaseModel):
    request_id: str
    answer: str
    evidence_ids: list[str]
    warnings: list[str]
