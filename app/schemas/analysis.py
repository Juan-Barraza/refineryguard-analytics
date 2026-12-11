"""Versioned, self-contained snapshot and analysis result."""

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.forecasting.selection import Selection, monthly_demand
from app.optimization.search import SearchResult
from app.schemas.assistant import ReasonCode
from app.simulation.metrics import CostAssumptions
from app.supply_risk.lead_time import LeadProfile, ProfileLevel
from app.supply_risk.plans import PlanAction

MaterialClass = Literal["A", "B", "C", "D", "E"]
StockedClass = Literal["A", "B", "C"]
Action = Literal["EXPEDITE", "BUY", "REVIEW_POLICY", "REVIEW_PLAN", "NONE"]
Priority = Literal["HIGH", "MEDIUM", "LOW"]
Identifier = Annotated[str, Field(min_length=1, max_length=100)]
Units = Annotated[int, Field(ge=0, le=10**12, strict=True)]
Days = Annotated[int, Field(ge=0, le=3_650, strict=True)]
Money = Annotated[Decimal, Field(ge=0, le=10**12, allow_inf_nan=False)]
Rate = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


class SnapshotInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DemandMonth(SnapshotInput):
    month: date
    demand: Units
    consumption: Units | None = None


class Material(SnapshotInput):
    code: Identifier
    material_class: MaterialClass
    family: Identifier | None = None
    supplier: Identifier | None = None
    new: bool = False
    installed: Units = 0
    consumed36: Units = 0
    lead_days: Days
    years: Literal[1, 2] = 1
    stock: Units
    unit_cost: Money = Decimal(0)
    history: list[DemandMonth] = Field(default_factory=list, max_length=120)


class PurchaseOrder(SnapshotInput):
    order_id: Identifier
    material_code: Identifier
    supplier: Identifier
    issued_on: date
    promised_on: date
    received_on: date | None = None
    quantity: Units
    cancelled: bool = False

    @model_validator(mode="after")
    def validate_dates(self):
        if self.promised_on < self.issued_on or (
            self.received_on is not None and self.received_on < self.issued_on
        ):
            raise ValueError("order dates must be on or after issuance")
        return self


class MaterialPlan(SnapshotInput):
    plan_id: Identifier
    material_code: Identifier
    quantity: Units
    needed_on: date
    lead_days: Days | None = None
    cancelled: bool = False
    linked_order_id: Identifier | None = None


class Costs(SnapshotInput):
    # Playbook experimental assumptions, overridable with snapshot values.
    holding_rate: Money = CostAssumptions.holding_rate
    shortage_a: Money = CostAssumptions.shortage_a
    shortage_b: Money = CostAssumptions.shortage_b
    shortage_c: Money = CostAssumptions.shortage_c
    order_cost: Money = CostAssumptions.order_cost
    urgency_rate: Money = CostAssumptions.urgency_rate
    service_targets: dict[StockedClass, Rate] = Field(default_factory=dict)

    def assumptions(self) -> CostAssumptions:
        return CostAssumptions(**self.model_dump(exclude={"service_targets"}))


class AnalysisRequest(SnapshotInput):
    schema_version: Literal["1.0"]
    run_id: Identifier
    as_of: date
    seed: int = Field(default=42, ge=0, le=2**64 - 1)
    horizon_months: int = Field(default=12, ge=1, le=24)
    iterations: int = Field(default=300, ge=1, le=1_000)
    mode: Identifier = "operational"
    snapshot_hash: Identifier
    costs: Costs = Field(default_factory=Costs)
    materials: list[Material] = Field(min_length=1)
    orders: list[PurchaseOrder] = Field(default_factory=list)
    plans: list[MaterialPlan] = Field(default_factory=list)
    # Assumed internal SLAs when the snapshot does not supply them.
    approval_days: Days = 15
    receipt_days: Days = 5

    @model_validator(mode="after")
    def validate_snapshot(self):
        codes = {item.code for item in self.materials}
        if len(codes) != len(self.materials):
            raise ValueError("material codes must be unique")
        if len({item.order_id for item in self.orders}) != len(self.orders):
            raise ValueError("purchase order IDs must be unique")
        if len({item.plan_id for item in self.plans}) != len(self.plans):
            raise ValueError("plan IDs must be unique")
        if any(row.material_code not in codes for row in [*self.orders, *self.plans]):
            raise ValueError("every order and plan must reference a material in the snapshot")
        for item in self.materials:
            if any(row.month > self.as_of for row in item.history):
                raise ValueError("history cannot include observations after the snapshot")
            monthly_demand((row.month, row.demand) for row in item.history)
        return self


class PolicyResult(BaseModel):
    pp: int
    sm: int
    qty: int


class RiskResult(BaseModel):
    p: float | None
    first_window: int | None
    horizon_months: int
    lead_p50: float | None
    lead_p90: float | None
    lead_n: int
    lead_level: ProfileLevel
    on_time_rate: float | None
    median_delay_days: float | None
    warnings: tuple[str, ...]

    @classmethod
    def from_profile(cls, outcome: dict, lead: LeadProfile, warnings: tuple[str, ...]):
        return cls(
            **outcome, lead_p50=lead.p50, lead_p90=lead.p90, lead_n=lead.n, lead_level=lead.level,
            on_time_rate=lead.on_time_rate, median_delay_days=lead.median_delay_days,
            warnings=tuple(sorted(set(lead.warnings + warnings))),
        )


class PlanActionResult(BaseModel):
    plan_id: str
    action: PlanAction
    qty: int
    due_on: date
    stock_reserved: int
    receipts_reserved: int
    linked_order_id: str | None


class MaterialResult(BaseModel):
    code: str
    forecast: Selection | None = None
    risk: RiskResult | None = None
    reference: PolicyResult | None = None
    proposal: PolicyResult | None = None
    action: Action = "NONE"
    due_on: date | None = None
    priority: Priority = "LOW"
    reason_codes: list[ReasonCode] = Field(default_factory=list)
    requires_technical: bool = False
    simulation: SearchResult | None = None
    plan_actions: list[PlanActionResult] = Field(default_factory=list)


class AnalysisResponse(BaseModel):
    schema_version: Literal["1.0"]
    run_id: str
    as_of: date
    seed: int
    horizon_months: int
    iterations: int
    mode: str
    snapshot_hash: str
    results: list[MaterialResult]
