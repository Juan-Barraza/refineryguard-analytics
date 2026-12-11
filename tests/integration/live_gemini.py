"""Manual demo smoke test.

Run explicitly with .venv/Scripts/python -m pytest -q tests/integration/live_gemini.py
after setting the Gemini configuration in the test process environment.
"""

import os

import pytest

from app.assistant.gemini import HttpLLM
from app.schemas.assistant import Evidence


def test_live_gemini_explains_invented_evidence():
    key = os.environ.get("LLM_API_KEY")
    model = os.environ.get("LLM_MODEL")
    base = os.environ.get("LLM_BASE_URL")
    if not all((key, model, base)):
        pytest.skip("Requires LLM_API_KEY, LLM_MODEL, and LLM_BASE_URL.")

    item = Evidence(evidence_id="invented-policy", stock=4, pp=2, sm=6, qty=0, source="invented")
    provider = HttpLLM(
        api_key=key, model=model, base_url=base,
        system_mode=os.environ.get("LLM_SYSTEM_MODE", "inline"),
    )
    answer = provider.reply("Explica la política de reposición.", {item.evidence_id: item}, source="invented")
    assert bool(answer.answer.strip())
    assert answer.evidence_ids == [item.evidence_id]
