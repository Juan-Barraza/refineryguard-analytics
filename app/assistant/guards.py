"""Enforce evidence-only context and a bounded, cited response."""

import json
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Literal

from app.schemas.assistant import Evidence, Source

MAX_CONTEXT_BYTES = 8_000
MAX_ANSWER_CHARS = 1_200
NUMBER = re.compile(r"[+-]?\d+(?:[.,]\d+)*")
ACTION_OBJECT = r"(?:compras?|[oó]rden(?:es)?|pedidos?|cambios?)"
ACTION_RESULT = r"(?:autorizad|aprobad|confirmad|ejecutad|cread|emitid|enviad|cancelad)[oa]s?"
ACTION_COMMAND = r"(?:compra|autoriza|aprueba|confirma|ejecuta|crea|emite|envía|cancela)"
ACTION_CLAIM = re.compile(
    rf"\b{ACTION_OBJECT}\s+(?:(?:ya|ha|han|sido|fue|fueron|está|están|quedó|quedaron)\s+){{0,4}}"
    rf"{ACTION_RESULT}\b"
    rf"|\b(?:he|hemos|se ha|se han|ya)\s+{ACTION_RESULT}\s+(?:(?:el|la|un|una|los|las)\s+)?"
    rf"{ACTION_OBJECT}\b"
    rf"|(?:^|[.!?;:\n])\s*(?:[¡¿\"«]\s*)?(?:por favor[, ]+)?{ACTION_COMMAND}\b",
    re.IGNORECASE,
)
MINIMUM_STOCK_CLAIM = re.compile(r"\bstock\s+m[ií]nimo\s*(?:\(\s*sm\s*\)|(?:es|de|:|=)\s*\d)", re.IGNORECASE)
VALUE_FIELDS = ("stock", "pp", "sm", "qty", "p_shortage")
SAFE_WARNINGS = {"INCERTIDUMBRE", "REVISION_HUMANA", "LLM_RATE_LIMIT"}


class GuardError(ValueError):
    """Input or output violated the assistant's evidence contract."""


@dataclass(frozen=True)
class Answer:
    answer: str
    evidence_ids: list[str]
    warnings: list[str]
    provider: Literal["local", "gemini"] = "local"


def validate_context(context: Sequence[Evidence]) -> dict[str, Evidence]:
    if not 1 <= len(context) <= 16:
        raise GuardError("Evidence must include between one and sixteen entries.")
    by_id = {item.evidence_id: item for item in context}
    if len(by_id) != len(context):
        raise GuardError("Evidence IDs must be unique.")
    if len(json.dumps([item.model_dump(mode="json") for item in context]).encode()) > MAX_CONTEXT_BYTES:
        raise GuardError("Evidence exceeds the payload limit.")
    return by_id


def validate_answer(payload: object, context: dict[str, Evidence]) -> Answer:
    if not isinstance(payload, dict) or set(payload) != {"answer", "evidence_ids", "warnings"}:
        raise GuardError("Expected an explanation, evidence IDs, and warnings.")
    answer, ids, warnings = payload["answer"], payload["evidence_ids"], payload["warnings"]
    if not isinstance(answer, str) or not answer.strip() or len(answer) > MAX_ANSWER_CHARS:
        raise GuardError("Explanation is empty or too long.")
    if not isinstance(ids, list) or not ids or len(ids) > len(context) or any(
        not isinstance(item, str) or item not in context for item in ids
    ) or len(set(ids)) != len(ids):
        raise GuardError("Explanation cites invalid evidence IDs.")
    if not isinstance(warnings, list) or len(warnings) > len(SAFE_WARNINGS) or any(
        not isinstance(item, str) or item not in SAFE_WARNINGS for item in warnings
    ):
        raise GuardError("Invalid explanation warnings.")

    allowed = {
        Decimal(str(value))
        for evidence_id in ids
        for field in VALUE_FIELDS
        if (value := getattr(context[evidence_id], field)) is not None
    }
    normalized = unicodedata.normalize("NFKC", answer)
    plain_text = normalized.translate(str.maketrans("", "", "*_`"))
    if ACTION_CLAIM.search(plain_text) or "@" in normalized or "://" in normalized:
        raise GuardError("Explanation contains disallowed content.")
    if MINIMUM_STOCK_CLAIM.search(plain_text):
        raise GuardError("Evidence does not contain a minimum stock target.")
    try:
        for match in NUMBER.finditer(normalized):
            number = Decimal(match.group().replace(",", "."))
            if normalized[match.end():].lstrip().startswith("%"):
                number /= 100
                if number not in {Decimal(str(context[item].p_shortage)) for item in ids
                                  if context[item].p_shortage is not None}:
                    raise GuardError("Percentage is absent from cited evidence.")
            elif number not in allowed:
                raise GuardError("Number is absent from cited evidence.")
    except InvalidOperation as exc:
        raise GuardError("Invalid numeric format in explanation.") from exc
    return Answer(answer, ids, warnings)


def model_context(context: dict[str, Evidence]) -> dict[str, Evidence]:
    """Use local aliases and allowlisted facts in place of caller identifiers and text."""
    return {
        alias: Evidence(evidence_id=alias, **item.model_dump(include={*VALUE_FIELDS, "reason_codes"}))
        for index, item in enumerate(context.values())
        for alias in (f"e{index + 1}",)
    }


def allow_provider(source: Source, context: dict[str, Evidence], *, allow_challenge: bool = False) -> bool:
    if source == "challenge":
        return allow_challenge and all(item.source == "challenge" for item in context.values())
    return source in ("demo", "invented") and all(item.source != "challenge" for item in context.values())
