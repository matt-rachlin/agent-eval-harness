"""LLM-as-judge adapters. Optional imports — install ``[judge-*]`` extras."""

from __future__ import annotations

import json
import re
from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel

ExpectedFormat = Literal["score_only", "score_reasoning"]

_INSTALL_HINT = "install agent-eval-harness[{extra}]"


class JudgeResponse(BaseModel):
    """Parsed result from a judge invocation."""

    score: float
    reasoning: str | None = None


@runtime_checkable
class Judge(Protocol):
    """Adapter contract for an LLM-as-judge backend."""

    model: str

    async def judge(
        self,
        prompt: str,
        *,
        expected_format: ExpectedFormat = "score_reasoning",
    ) -> JudgeResponse: ...


# ---------------------------------------------------------------------------
# Response parsing
# ---------------------------------------------------------------------------

_NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?")


def parse_judge_text(text: str) -> JudgeResponse:
    """Parse judge output. Tries JSON first, then leading-number fallback."""

    text = text.strip()
    if not text:
        raise ValueError("empty judge response")

    # Try JSON (possibly wrapped in code fences).
    cleaned = text
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        data = None
    if isinstance(data, dict) and "score" in data:
        score = float(data["score"])
        reasoning = data.get("reasoning")
        return JudgeResponse(
            score=_clamp(score),
            reasoning=str(reasoning) if reasoning is not None else None,
        )

    match = _NUMBER_RE.search(text)
    if match is None:
        raise ValueError(f"no numeric score found in judge response: {text!r}")
    score = float(match.group(0))
    rest = text[match.end() :].lstrip(" :,-\t")
    return JudgeResponse(score=_clamp(score), reasoning=rest or None)


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, value))


# ---------------------------------------------------------------------------
# Anthropic
# ---------------------------------------------------------------------------


class AnthropicJudge:
    """Judge backed by the Anthropic SDK. Requires ``[judge-anthropic]`` extra."""

    def __init__(self, model: str, client: Any | None = None, *, max_tokens: int = 512) -> None:
        if client is None:
            try:
                import anthropic
            except ImportError as exc:  # pragma: no cover - exercised via tests with stub
                raise RuntimeError(_INSTALL_HINT.format(extra="judge-anthropic")) from exc
            client = anthropic.AsyncAnthropic()
        self.model = model
        self._client = client
        self._max_tokens = max_tokens

    async def judge(
        self,
        prompt: str,
        *,
        expected_format: ExpectedFormat = "score_reasoning",
    ) -> JudgeResponse:
        message = await self._client.messages.create(
            model=self.model,
            max_tokens=self._max_tokens,
            messages=[{"role": "user", "content": _augment_prompt(prompt, expected_format)}],
        )
        text = _anthropic_text(message)
        return parse_judge_text(text)


def _anthropic_text(message: Any) -> str:
    parts: list[str] = []
    for block in getattr(message, "content", []) or []:
        text = getattr(block, "text", None)
        if isinstance(text, str):
            parts.append(text)
    return "".join(parts)


# ---------------------------------------------------------------------------
# OpenAI
# ---------------------------------------------------------------------------


class OpenAIJudge:
    """Judge backed by the OpenAI SDK. Requires ``[judge-openai]`` extra."""

    def __init__(self, model: str, client: Any | None = None, *, max_tokens: int = 512) -> None:
        if client is None:
            try:
                import openai
            except ImportError as exc:  # pragma: no cover
                raise RuntimeError(_INSTALL_HINT.format(extra="judge-openai")) from exc
            client = openai.AsyncOpenAI()
        self.model = model
        self._client = client
        self._max_tokens = max_tokens

    async def judge(
        self,
        prompt: str,
        *,
        expected_format: ExpectedFormat = "score_reasoning",
    ) -> JudgeResponse:
        response = await self._client.chat.completions.create(
            model=self.model,
            max_tokens=self._max_tokens,
            messages=[{"role": "user", "content": _augment_prompt(prompt, expected_format)}],
        )
        text = response.choices[0].message.content or ""
        return parse_judge_text(text)


# ---------------------------------------------------------------------------
# Ollama
# ---------------------------------------------------------------------------


class OllamaJudge:
    """Judge backed by a local Ollama server. Requires ``[judge-ollama]`` extra."""

    def __init__(self, model: str, client: Any | None = None) -> None:
        if client is None:
            try:
                import ollama
            except ImportError as exc:  # pragma: no cover
                raise RuntimeError(_INSTALL_HINT.format(extra="judge-ollama")) from exc
            client = ollama.AsyncClient()
        self.model = model
        self._client = client

    async def judge(
        self,
        prompt: str,
        *,
        expected_format: ExpectedFormat = "score_reasoning",
    ) -> JudgeResponse:
        response = await self._client.chat(
            model=self.model,
            messages=[{"role": "user", "content": _augment_prompt(prompt, expected_format)}],
        )
        # ollama responses are typed as TypedDicts or objects with .message.content
        message = response["message"] if isinstance(response, dict) else response.message
        content = message["content"] if isinstance(message, dict) else message.content
        return parse_judge_text(str(content))


def _augment_prompt(prompt: str, expected_format: ExpectedFormat) -> str:
    if expected_format == "score_only":
        suffix = "\n\nRespond with a single number between 0.0 and 1.0 and nothing else."
    else:
        suffix = '\n\nRespond as JSON: {"score": <0.0-1.0>, "reasoning": "<short explanation>"}.'
    return prompt.rstrip() + suffix


__all__ = [
    "AnthropicJudge",
    "ExpectedFormat",
    "Judge",
    "JudgeResponse",
    "OllamaJudge",
    "OpenAIJudge",
    "parse_judge_text",
]
