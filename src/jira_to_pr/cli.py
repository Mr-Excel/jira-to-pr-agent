"""Command line: `jira-to-pr demo` and `jira-to-pr run SHOP-1 --repo ../shop`."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path

from . import github, settings, tickets
from .agent import Outcome, solve
from .models import ClaudeModel, ScriptedModel
from .trace import Trace
from .workspace import Workspace

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="jira-to-pr", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("demo", help="Watch the harness work on a sample shop. No API key, no cost.")
    run = commands.add_parser("run", help="Solve one ticket with a real model.")
    run.add_argument("ticket", help="A Jira key such as SHOP-1, or a path to a ticket file ending in .json")
    run.add_argument("--repo", type=Path, required=True, help="Path to a git repository on this computer")
    run.add_argument("--max-usd", type=float, help="Stop when this much is spent")
    run.add_argument(
        "--open-pr", action="store_true", help="After you approve the change, push it and open a draft pull request"
    )
    args = parser.parse_args(argv)
    try:
        return demo() if args.command == "demo" else real(args)
    except (KeyError, ValueError, RuntimeError, OSError) as problem:
        message = f"{problem.args[0]} is not set." if isinstance(problem, KeyError) else str(problem)
        print(f"Can't run: {message}", file=sys.stderr)
        return 2


def demo() -> int:
    print(
        "This demo plays back a script instead of calling a model. It shows what the harness does, not how clever a model is.\n"
    )
    with tempfile.TemporaryDirectory() as temp:
        repo = sample_repo(Path(temp))
        ticket = tickets.from_file(EXAMPLES / "tickets" / "SHOP-1.json")
        script = EXAMPLES / "replies" / "SHOP-1.json"
        rules = settings.load(repo)
        ws = Workspace(repo, f"agent/{ticket.key.lower()}", rules)
        try:
            out = solve(
                ticket,
                ws,
                ScriptedModel.from_file(script, "planner"),
                ScriptedModel.from_file(script, "worker"),
                rules,
                Trace(show=print),
            )
            show(out)
        finally:
            ws.close()
    return 0 if out.ok else 1


def real(args: argparse.Namespace) -> int:
    rules = settings.load(args.repo)
    if args.max_usd is not None:
        rules = replace(rules, max_usd=args.max_usd)
    if args.ticket.endswith(".json"):
        ticket = tickets.from_file(Path(args.ticket))
    else:
        ticket = tickets.from_jira(
            args.ticket, os.environ["JIRA_URL"], os.environ["JIRA_EMAIL"], os.environ["JIRA_API_TOKEN"]
        )
        if rules.jira_label not in ticket.labels:
            raise ValueError(f"{ticket.key} doesn't have the label {rules.jira_label!r}. A person must add it first.")
    token = os.environ["GITHUB_TOKEN"] if args.open_pr else ""
    planner, worker = ClaudeModel(rules.planner_model), ClaudeModel(rules.worker_model)
    base = subprocess.run(
        ["git", "branch", "--show-current"], cwd=args.repo, capture_output=True, text=True
    ).stdout.strip()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    log = Path("runs") / f"{ticket.key}-{stamp}.jsonl"
    ws = Workspace(args.repo, f"agent/{ticket.key.lower()}-{stamp}", rules)
    try:
        out = solve(ticket, ws, planner, worker, rules, Trace(log, print))
        show(out)
        print(f"Full record: {log}")
        if out.ok and args.open_pr:
            if input("\nOpen a draft pull request with this change? Type yes: ").strip().lower() == "yes":
                print(github.open_draft(ticket, ws, out, token, base or "main"))
            else:
                print("Nothing was pushed.")
    finally:
        ws.close()
    return 0 if out.ok else 1


def show(out: Outcome) -> None:
    print(f"\n{out.diff or '(no change)'}")
    print(f"Replies: {out.replies}   Sent back by the checks: {out.refused}   Cost: ${out.usd:.2f}")


def sample_repo(folder: Path) -> Path:
    """Turn examples/shop into its own git repository."""
    repo = folder / "shop"
    shutil.copytree(EXAMPLES / "shop", repo, ignore=shutil.ignore_patterns("__pycache__"))
    for command in (
        ["init", "--quiet", "-b", "main"],
        ["add", "--all"],
        ["-c", "user.name=demo", "-c", "user.email=demo@localhost", "commit", "--quiet", "-m", "Sample shop"],
    ):
        subprocess.run(["git", *command], cwd=repo, check=True, capture_output=True)
    return repo


if __name__ == "__main__":
    raise SystemExit(main())
