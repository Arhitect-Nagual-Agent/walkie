"""What the brain thinks with: one model behind one call — what walkie sees and your words in; words or tool calls
out.

walkie's model is a live Claude Code session on your Claude subscription (walkie.claude_live.LiveClaude). Its answer
is words, said while it writes them (``Reply.stream``), or tool calls; a failure returns None — the caller decides
what to say.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from walkie.speech import Speech


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict  # JSON schema of an object


@dataclass
class Reply:
    calls: list[tuple[str, dict]] = field(default_factory=list)
    stream: Speech | None = None  # words said as the brain writes them: the rest comes later


class Model(Protocol):
    name: str
    limited: bool  # the subscription's limit refuses it now

    def prepare(self, system: str) -> None:
        """The prompt it will think with, known ahead."""

    def warm(self) -> None:
        """Gets ready now, so the first phrase does not wait for it."""

    def close(self) -> None:
        """Lets go of whatever it holds."""

    def hear(self, role: str, text: str) -> None:
        """Something of the talk it has not seen: told with its next message."""

    def forget(self) -> None:
        """What it has just read must not stay with it."""

    def call(self, system: str, turns: list[tuple[str, str]], tools: list[Tool], timeout: float,
             message: str | None = None, question: str | None = None) -> Reply | None:
        """``turns`` — (role, text), role «user» or «model», the new message last; ``message`` — what is new of it
        for a model that heard the talk; ``question`` — your words."""
