from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock

import pytest

from agent_eval_harness.engine.judges import (
    AnthropicJudge,
    JudgeResponse,
    OllamaJudge,
    OpenAIJudge,
    parse_judge_text,
)


def test_parse_judge_text_json() -> None:
    r = parse_judge_text('{"score": 0.8, "reasoning": "good"}')
    assert r.score == 0.8
    assert r.reasoning == "good"


def test_parse_judge_text_json_with_fences() -> None:
    r = parse_judge_text('```json\n{"score": 0.4, "reasoning": "meh"}\n```')
    assert r.score == 0.4
    assert r.reasoning == "meh"


def test_parse_judge_text_leading_number_with_reasoning() -> None:
    r = parse_judge_text("0.6: it kind of worked")
    assert r.score == 0.6
    assert r.reasoning == "it kind of worked"


def test_parse_judge_text_score_only() -> None:
    r = parse_judge_text("0.95")
    assert r.score == 0.95
    assert r.reasoning is None


def test_parse_judge_text_clamps() -> None:
    assert parse_judge_text("1.7").score == 1.0
    assert parse_judge_text("-0.3").score == 0.0


def test_parse_judge_text_empty_raises() -> None:
    with pytest.raises(ValueError, match="empty"):
        parse_judge_text("   ")


def test_parse_judge_text_no_number_raises() -> None:
    with pytest.raises(ValueError, match="numeric score"):
        parse_judge_text("garbage with no score")


# ---------------------------------------------------------------------------
# Adapter contract tests via stub clients
# ---------------------------------------------------------------------------


class _AnthropicBlock:
    def __init__(self, text: str) -> None:
        self.text = text


class _AnthropicMessage:
    def __init__(self, text: str) -> None:
        self.content = [_AnthropicBlock(text)]


async def test_anthropic_judge_parses_response() -> None:
    client = AsyncMock()
    client.messages.create = AsyncMock(return_value=_AnthropicMessage("0.7: solid"))
    judge = AnthropicJudge("claude-sonnet-4-6", client=client)
    response = await judge.judge("Did it work?")
    assert isinstance(response, JudgeResponse)
    assert response.score == 0.7
    assert response.reasoning == "solid"
    args = client.messages.create.await_args
    assert args.kwargs["model"] == "claude-sonnet-4-6"
    assert "0.0-1.0" in args.kwargs["messages"][0]["content"]


async def test_anthropic_judge_score_only_prompt() -> None:
    client = AsyncMock()
    client.messages.create = AsyncMock(return_value=_AnthropicMessage("0.9"))
    judge = AnthropicJudge("m", client=client)
    response = await judge.judge("q", expected_format="score_only")
    assert response.score == 0.9
    content = client.messages.create.await_args.kwargs["messages"][0]["content"]
    assert "single number" in content


class _OpenAIChoice:
    def __init__(self, content: str) -> None:
        self.message = type("M", (), {"content": content})


class _OpenAIResponse:
    def __init__(self, content: str) -> None:
        self.choices = [_OpenAIChoice(content)]


async def test_openai_judge_parses_response() -> None:
    client = AsyncMock()
    client.chat.completions.create = AsyncMock(
        return_value=_OpenAIResponse('{"score": 0.3, "reasoning": "wrong"}')
    )
    judge = OpenAIJudge("gpt-x", client=client)
    response = await judge.judge("Q?")
    assert response.score == 0.3
    assert response.reasoning == "wrong"


async def test_ollama_judge_parses_dict_response() -> None:
    client = AsyncMock()
    client.chat = AsyncMock(return_value={"message": {"role": "assistant", "content": "0.55 meh"}})
    judge = OllamaJudge("llama3", client=client)
    response = await judge.judge("Q?")
    assert response.score == 0.55
    assert response.reasoning == "meh"


async def test_ollama_judge_parses_object_response() -> None:
    message = type("Msg", (), {"content": "0.2"})()
    response_obj = type("Resp", (), {"message": message})()
    client = AsyncMock()
    client.chat = AsyncMock(return_value=response_obj)
    judge = OllamaJudge("llama3", client=client)
    out = await judge.judge("Q?")
    assert out.score == 0.2


async def test_judge_protocol_runtime_check() -> None:
    from agent_eval_harness.engine.judges import Judge

    class Stub:
        model = "x"

        async def judge(
            self, prompt: str, *, expected_format: Any = "score_reasoning"
        ) -> JudgeResponse:
            return JudgeResponse(score=1.0)

    assert isinstance(Stub(), Judge)
