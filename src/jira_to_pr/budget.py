"""Stop a run that costs too much or goes round in circles."""

from __future__ import annotations

from dataclasses import dataclass

from .models import Usage, cost


class Stopped(Exception):
    """The harness ended the run. The message says why, in words a person can act on."""


@dataclass
class Budget:
    max_usd: float
    max_replies: int
    usd: float = 0.0
    replies: int = 0

    def check(self) -> None:
        """Called before every model call, so a run can pass the limit by one reply at most."""
        if self.usd >= self.max_usd:
            raise Stopped(f"Spent ${self.usd:.2f} of the ${self.max_usd:.2f} limit.")
        if self.replies >= self.max_replies:
            raise Stopped(f"Used all {self.max_replies} replies.")

    def add(self, model: str, usage: Usage) -> float:
        spent = cost(model, usage)
        self.usd += spent
        self.replies += 1
        return spent
