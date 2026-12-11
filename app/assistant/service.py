"""Generate explanations without giving the assistant execution capabilities."""

from typing import Protocol

from app.assistant.guards import Answer, validate_answer, validate_context
from app.schemas.assistant import Evidence, Source


class ServiceUnavailable(RuntimeError):
    """The configured assistant provider could not return a valid explanation."""


class LLMClient(Protocol):
    def reply(self, question: str, context: dict[str, Evidence]) -> object: ...


class StubLLM:
    _REASONS = {
        "POSITION_ABOVE_PP": "La posición de inventario supera el punto de pedido.",
        "REORDER_POINT_REACHED": "La posición de inventario alcanzó el punto de pedido.",
        "OPEN_ORDER_LATE": "La recepción prevista puede llegar después del faltante.",
        "PROJECTED_SHORTAGE": "La proyección indica riesgo de faltante.",
        "POLICY_CHANGE": "La simulación identificó un ajuste de política para evaluar.",
        "NO_FEASIBLE_POLICY": "Las políticas evaluadas no alcanzaron el objetivo de servicio.",
        "PLAN_GAP": "La reserva del plan tiene un déficit.",
        "PLAN_DEADLINE_PASSED": "El plan requiere atención por su fecha límite.",
        "CANCELLED_PLAN_LINKED_ORDER": "La orden vinculada al plan cancelado requiere revisión.",
    }

    def reply(self, question: str, context: dict[str, Evidence]) -> object:
        first = next(iter(context.values()))
        parts = [self._REASONS[code] for code in dict.fromkeys(first.reason_codes) if code in self._REASONS]
        for field, label in (("stock", "Stock"), ("pp", "Punto de pedido"), ("sm", "Stock máximo"),
                             ("qty", "Cantidad calculada"), ("p_shortage", "Probabilidad de faltante")):
            value = getattr(first, field)
            if value is not None:
                rendered = f"{value:.12f}".rstrip("0").rstrip(".") if isinstance(value, float) else str(value)
                if isinstance(value, float) and float(rendered) != value:
                    continue
                parts.append(f"{label}: {rendered}.")
        if not parts:
            parts.append("La evidencia no incluye datos suficientes para una conclusión.")
        parts.append("Se recomienda una revisión humana.")
        return {"answer": " ".join(parts), "evidence_ids": [first.evidence_id], "warnings": []}


def explain(
    question: str, context: list[Evidence], *, source: Source = "unknown",
) -> Answer:
    evidence = validate_context(context)
    return validate_answer(StubLLM().reply(question, evidence), evidence)
