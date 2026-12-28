"""The model behind one small interface, so the harness never depends on a vendor."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol


@dataclass(frozen=True)
class Usage:
    input: int = 0
    output: int = 0
    cache_write: int = 0
    cache_read: int = 0


@dataclass(frozen=True)
class Reply:
    content: list[dict[str, Any]]
    stop_reason: str
    usage: Usage


class Model(Protocol):
    name: str

    def reply(self, system: str, messages: list[dict], tools: list[dict]) -> Reply: ...


# US dollars per million tokens: input, output, 5-minute cache write, cache read.
# From https://platform.claude.com/docs/en/about-claude/pricing on 28 December 2026. Check it before you rely on it.
PRICES: dict[str, tuple[float, float, float, float]] = {
    "claude-opus-5-6": (4.00, 20.00, 5.00, 0.20),
    "claude-sonnet-5-6": (2.00, 10.00, 2.50, 0.10),
    "scripted": (0, 0, 0, 0),
}


def cost(model: str, usage: Usage) -> float:
    i, o, w, r = PRICES[model]
    return (usage.input * i + usage.output * o + usage.cache_write * w + usage.cache_read * r) / 1_000_000


class ClaudeModel:
    def __init__(self, name: str, client: Any = None):
        if name not in PRICES:
            raise ValueError(f"No price for {name}. Add it to PRICES, or the spending limit can't work.")
        import anthropic

        self.name = name
        self.client = client or anthropic.Anthropic()

    def reply(self, system: str, messages: list[dict], tools: list[dict]) -> Reply:
        r = self.client.messages.create(
            model=self.name,
            max_tokens=16_000,
            system=system,
            messages=messages,
            tools=tools,
            cache_control={"type": "ephemeral"},  # the conversation is resent on every turn, so cache it
        )
        u = r.usage
        return Reply(
            # Sent back unchanged on the next turn, including any thinking blocks.
            content=[block.to_dict() for block in r.content],
            stop_reason=r.stop_reason or "unknown",
            usage=Usage(
                u.input_tokens, u.output_tokens, u.cache_creation_input_tokens or 0, u.cache_read_input_tokens or 0
            ),
        )


class ScriptedModel:
    """Plays back tool calls from a file. It lets you watch the harness, and test it, with no API key and no cost.

    It is not intelligent. It proves what the harness does, never what a real model can do.
    """

    name = "scripted"

    def __init__(self, replies: list[list[dict[str, Any]]]):
        self.replies = list(replies)
        self.count = 0

    @classmethod
    def from_file(cls, path: Path, role: str) -> ScriptedModel:
        return cls(json.loads(path.read_text())[role])

    def reply(self, system: str, messages: list[dict], tools: list[dict]) -> Reply:
        if self.count >= len(self.replies):
            raise RuntimeError("The script has no more replies.")
        calls = self.replies[self.count]
        self.count += 1
        content = [
            {"type": "tool_use", "id": f"call_{self.count}_{i}", "name": c["name"], "input": c["input"]}
            for i, c in enumerate(calls)
        ]
        return Reply(content, "tool_use", Usage())
