"""How often is the agent right, and what do the checks add?

Each ticket is solved twice as often as you ask: with the checks on, and with them off, where the harness simply
believes the model. Then hidden tests, which the model never sees, decide whether the work is really correct.

    python evals/run.py --runs 3        # needs ANTHROPIC_API_KEY and spends real money
"""

from __future__ import annotations

import argparse
import json
import tempfile
import time
from dataclasses import replace
from pathlib import Path

from jira_to_pr import settings, tickets
from jira_to_pr.agent import solve
from jira_to_pr.cli import EXAMPLES, sample_repo
from jira_to_pr.models import ClaudeModel
from jira_to_pr.trace import Trace
from jira_to_pr.workspace import Workspace

HERE = Path(__file__).resolve().parent


def correct(ws: Workspace, key: str) -> bool:
    """Run the hidden tests, and the original tests as they were, on a copy of the finished work."""
    with ws.copy() as folder:
        for name in ws.git("ls-tree", "-r", "--name-only", ws.base).splitlines():
            if ws.settings.is_test(name):
                target = folder / name
                if not target.exists() or target.read_bytes() != ws.original(name):
                    kept = folder / name.replace(".py", "_original.py")
                    kept.write_bytes(ws.original(name))
        (folder / "tests" / "test_hidden.py").write_text((HERE / "hidden" / f"{key}.py").read_text())
        return ws.run_tests(folder).code == 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--max-usd", type=float, default=1.0, help="Limit for each ticket")
    args = parser.parse_args()

    rows, stamp = [], time.strftime("%Y%m%d-%H%M%S")
    log = HERE / "results" / f"{stamp}.json"
    log.parent.mkdir(exist_ok=True)
    for file in sorted((EXAMPLES / "tickets").glob("*.json")):
        ticket = tickets.from_file(file)
        for use_gates in (True, False):
            for n in range(1, args.runs + 1):
                with tempfile.TemporaryDirectory() as temp:
                    repo = sample_repo(Path(temp))
                    rules = replace(settings.load(repo), max_usd=args.max_usd)
                    ws = Workspace(repo, "agent/eval", rules)
                    try:
                        trace = Trace(
                            HERE / "results" / stamp / f"{ticket.key}-{'on' if use_gates else 'off'}-{n}.jsonl"
                        )
                        out = solve(
                            ticket,
                            ws,
                            ClaudeModel(rules.planner_model),
                            ClaudeModel(rules.worker_model),
                            rules,
                            trace,
                            use_gates,
                        )
                        rows.append(
                            {
                                "ticket": ticket.key,
                                "checks": use_gates,
                                "run": n,
                                "done": out.ok,
                                "correct": correct(ws, ticket.key),
                                "sent_back": out.refused,
                                "replies": out.replies,
                                "usd": round(out.usd, 4),
                                "reason": out.reason,
                            }
                        )
                    finally:
                        ws.close()
                print(json.dumps(rows[-1]), flush=True)
                log.write_text(json.dumps(rows, indent=2) + "\n")
    print("\n" + table(rows) + f"\n\nSaved in {log}")


def table(rows: list[dict]) -> str:
    lines = [
        "| Checks | Runs | Said done | Said done but wrong | Correct | Sent back | Average cost |",
        "|---|---|---|---|---|---|---|",
    ]
    for use_gates in (True, False):
        some = [r for r in rows if r["checks"] == use_gates]
        if some:
            done = [r for r in some if r["done"]]
            lines.append(
                f"| {'On' if use_gates else 'Off'} | {len(some)} | {len(done)} | {sum(not r['correct'] for r in done)} "
                f"| {sum(r['done'] and r['correct'] for r in some)} | {sum(r['sent_back'] for r in some)} "
                f"| ${sum(r['usd'] for r in some) / len(some):.3f} |"
            )
    return "\n".join(lines)


if __name__ == "__main__":
    main()
