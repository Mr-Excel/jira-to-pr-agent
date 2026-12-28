"""The checks that decide whether the work is finished. The model has no say in them."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .settings import Settings
from .workspace import Workspace

SECRET = re.compile(
    r"AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{36}|sk-[A-Za-z0-9_-]{32,}|xox[abpr]-[A-Za-z0-9-]{20,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----"
)


@dataclass(frozen=True)
class Gate:
    name: str
    passed: bool
    detail: str = ""

    def __str__(self) -> str:
        return f"{'PASS' if self.passed else 'FAIL'}  {self.name}" + (f" ({self.detail})" if self.detail else "")


def check(ws: Workspace, planned: set[str], settings: Settings) -> list[Gate]:
    changed = ws.changes()
    tests = [f for f in changed if settings.is_test(f)]
    outside = sorted(set(changed) - planned)
    lines = sum(changed.values())
    added = [line for line in ws.diff().splitlines() if line.startswith("+") and not line.startswith("+++")]

    gates = [
        Gate("Something changed", bool(changed)),
        Gate("Only planned files changed", not outside, f"Not in the plan: {', '.join(outside)}" if outside else ""),
        Gate(
            f"The change is at most {settings.max_diff_lines} lines", lines <= settings.max_diff_lines, f"{lines} lines"
        ),
        Gate("No secrets in the change", not any(SECRET.search(line) for line in added)),
        Gate(
            "A test was added or changed", bool(tests), "" if tests else "Add a test that shows the ticket is solved."
        ),
    ]
    if not all(g.passed for g in gates):
        return gates  # no point running tests on work that is already refused

    with ws.copy() as folder:
        run = ws.run_tests(folder)
    gates.append(Gate("All tests pass", run.code == 0, "" if run.code == 0 else tail(run.output)))

    # A model can make tests pass by weakening them. So the old tests must pass too, exactly as they were.
    old = {f: before for f in tests if (before := ws.original(f)) is not None}
    if old:
        with ws.copy() as folder:
            for name, content in old.items():
                (folder / name).write_bytes(content)
            run = ws.run_tests(folder)
        gates.append(Gate("The original tests still pass", run.code == 0, "" if run.code == 0 else tail(run.output)))

    # A test that also passes on the old code proves nothing about this ticket. Running the same files on both
    # versions also catches an empty test file, which would "fail" everywhere because there is nothing to run.
    with ws.copy() as folder:
        now = ws.run_tests(folder, *tests)
    with ws.copy(original=True) as folder:
        for name in tests:
            target = folder / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((ws.root / name).read_bytes())
        before = ws.run_tests(folder, *tests)
    detail = ""
    if now.code != 0:
        detail = "On its own, the test file doesn't pass on your code. " + tail(now.output)
    elif before.code == 0:
        detail = "It passes without your fix, so it doesn't test the ticket."
    gates.append(Gate("The new test fails on the old code", not detail, detail))
    return gates


def tail(text: str, size: int = 1500) -> str:
    text = text.strip()
    return text if len(text) <= size else "..." + text[-size:]
