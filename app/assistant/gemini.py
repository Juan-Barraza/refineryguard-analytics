"""Gemini generateContent transport for explicitly marked synthetic evidence."""

import json
import re
from collections.abc import Callable
from dataclasses import replace
from time import sleep

import httpx

from app.assistant.guards import Answer, allow_provider, model_context, validate_answer, validate_context
from app.assistant.prompt import SYSTEM_PROMPT, build_prompt
from app.schemas.assistant import Evidence, Source

MAX_PROVIDER_BYTES = 32_768
MAX_OUTPUT_TOKENS = 384


class GeminiError(RuntimeError):
    """Gemini could not supply an explanation."""


class RateLimited(GeminiError):
    """The provider exhausted its retry allowance for this request."""


class HttpLLM:
    def __init__(
        self, *, api_key: str, model: str, base_url: str, system_mode: str = "inline",
        transport: httpx.BaseTransport | None = None, sleep: Callable[[float], None] = sleep,
        allow_challenge: bool = False,
    ) -> None:
        model = model.removeprefix("models/")
        try:
            base = httpx.URL(base_url)
        except httpx.InvalidURL:
            raise GeminiError("Invalid Gemini configuration.") from None
        if (
            not api_key or not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", model)
            or base.scheme != "https" or not base.host or base.userinfo or base.query or base.fragment
            or system_mode not in ("inline", "instruction")
        ):
            raise GeminiError("Invalid Gemini configuration.")
        self._url = base.copy_with(path=f"{base.path.rstrip('/')}/models/{model}:generateContent")
        self._key = api_key
        self._mode = system_mode
        self._transport = transport
        self._sleep = sleep
        self._allow_challenge = allow_challenge

    def reply(self, question: str, context: dict[str, Evidence], *, source: Source) -> Answer:
        if not allow_provider(source, context, allow_challenge=self._allow_challenge):
            raise GeminiError("Evidence source is not enabled for Gemini.")
        aliased = model_context(validate_context(list(context.values())))
        user_text = build_prompt(question, aliased)
        if self._mode == "inline":
            user_text = f"{SYSTEM_PROMPT}\n\n{user_text}"
        payload = {
            "contents": [{"role": "user", "parts": [{"text": user_text}]}],
            "generationConfig": {
                "maxOutputTokens": MAX_OUTPUT_TOKENS,
                "temperature": 0,
                "responseMimeType": "application/json",
            },
        }
        if self._mode == "instruction":
            payload["systemInstruction"] = {"parts": [{"text": SYSTEM_PROMPT}]}

        try:
            result = self._generate(payload)
            candidate = result["candidates"][0]
            if candidate.get("finishReason") not in (None, "STOP"):
                raise GeminiError("Incomplete provider response.")
            text = "".join(part["text"] for part in candidate["content"]["parts"])
            validated = validate_answer(json.loads(text), aliased)
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise GeminiError("Invalid or unavailable provider response.") from None
        to_original = dict(zip(aliased, context))
        return replace(validated, evidence_ids=[to_original[alias] for alias in validated.evidence_ids], provider="gemini")

    def _generate(self, payload: dict) -> dict:
        with httpx.Client(
            transport=self._transport, timeout=5.0, trust_env=False, follow_redirects=False,
            headers={"x-goog-api-key": self._key},
        ) as client:
            for attempt in range(2):
                with client.stream("POST", self._url, json=payload) as response:
                    status = response.status_code
                    if status == 429 and attempt:
                        raise RateLimited("Provider rate limited the request.")
                    if not attempt and (status == 429 or 500 <= status < 600):
                        delay = _retry_delay(response.headers.get("Retry-After")) if status == 429 else 0.2
                    else:
                        response.raise_for_status()
                        content = bytearray()
                        for chunk in response.iter_bytes():
                            if len(content) + len(chunk) > MAX_PROVIDER_BYTES:
                                raise GeminiError("Provider response exceeds the size limit.")
                            content.extend(chunk)
                        return json.loads(content)
                self._sleep(delay)
        raise GeminiError("Provider response unavailable.")


def _retry_delay(value: str | None) -> float:
    if value is not None and value.isascii() and value.isdecimal():
        return 1.0 if value.strip("0") else 0.2
    return 0.2
