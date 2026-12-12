"""Generate explanations without giving the assistant execution capabilities."""

import os
from decimal import Decimal
from typing import Protocol

from app.assistant.gemini import GeminiError, HttpLLM, RateLimited
from app.assistant.guards import Answer, allow_provider, validate_answer, validate_context
from app.schemas.assistant import Evidence, Source


class ServiceUnavailable(RuntimeError):
    """The configured assistant provider could not return a valid explanation."""


class LLMClient(Protocol):
    def reply(self, question: str, context: dict[str, Evidence], *, source: Source) -> Answer: ...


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

    def reply(self, question: str, context: dict[str, Evidence], *, source: Source) -> Answer:
        first = next(iter(context.values()))
        parts = [self._REASONS[code] for code in dict.fromkeys(first.reason_codes) if code in self._REASONS]
        for field, label in (("stock", "Stock"), ("pp", "Punto de pedido"), ("sm", "Stock máximo"),
                             ("qty", "Cantidad calculada"), ("p_shortage", "Probabilidad de faltante")):
            value = getattr(first, field)
            if value is not None:
                rendered = format(Decimal(str(value)), "f")
                parts.append(f"{label}: {rendered}.")
        if not parts:
            parts.append("La evidencia no incluye datos suficientes para una conclusión.")
        parts.append("Se recomienda una revisión humana.")
        return validate_answer(
            {"answer": " ".join(parts), "evidence_ids": [first.evidence_id], "warnings": []}, context,
        )


def env_enabled(name: str) -> bool:
    return os.environ.get(name, "").casefold() in {"1", "true", "yes", "on"}


def client_from_env() -> LLMClient:
    if not env_enabled("LLM_ENABLED"):
        return StubLLM()
    key = os.environ.get("LLM_API_KEY")
    if not key:
        return StubLLM()
    return HttpLLM(
        api_key=key, model=os.environ.get("LLM_MODEL", ""),
        base_url=os.environ.get("LLM_BASE_URL", ""),
        system_mode=os.environ.get("LLM_SYSTEM_MODE", "inline"),
        allow_challenge=env_enabled("LLM_ALLOW_CHALLENGE"),
    )


def explain(
    question: str, context: list[Evidence], *, source: Source = "unknown",
) -> Answer:
    evidence = validate_context(context)
    if not allow_provider(source, evidence, allow_challenge=env_enabled("LLM_ALLOW_CHALLENGE")):
        return StubLLM().reply(question, evidence, source=source)
    try:
        return client_from_env().reply(question, evidence, source=source)
    except RateLimited:
        fallback = StubLLM().reply(question, evidence, source=source)
        return Answer(fallback.answer, fallback.evidence_ids, ["LLM_RATE_LIMIT"])
    except GeminiError:
        raise ServiceUnavailable from None
