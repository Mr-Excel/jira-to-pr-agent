"""Push the branch and open a draft pull request. Only runs after a person says yes."""

from __future__ import annotations

import re

import httpx2

from .agent import Outcome
from .tickets import Ticket
from .workspace import Workspace


def repo_name(remote: str) -> str:
    match = re.search(r"github\.com[:/]([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", remote.strip())
    if not match:
        raise ValueError(f"The remote {remote!r} is not on GitHub.")
    return f"{match[1]}/{match[2]}"


def body(ticket: Ticket, out: Outcome) -> str:
    checks = "\n".join(f"- {'✅' if g.passed else '❌'} {g.name}" for g in out.gates)
    return (
        f"**Ticket:** {ticket.key}: {ticket.summary}\n\n"
        f"**Cause:** {out.plan.cause}\n\n"
        f"**What changed:** {out.summary}\n\n"
        f"**Checks run by the harness**\n{checks}\n\n"
        f"Written by an AI agent in {out.replies} replies for ${out.usd:.2f}. "
        f"The checks sent the work back {out.refused} times. A person must review it before it is merged."
    )


def open_draft(
    ticket: Ticket, ws: Workspace, out: Outcome, token: str, base: str, client: httpx2.Client | None = None
) -> str:
    """Push with your own git login, then create the pull request. Returns its address."""
    name = repo_name(ws.git("remote", "get-url", "origin"))
    ws.commit(f"{ticket.key}: {ticket.summary}")
    ws.git("push", "--quiet", "origin", f"HEAD:refs/heads/{ws.branch}")
    client = client or httpx2.Client(timeout=30)
    reply = client.post(
        f"https://api.github.com/repos/{name}/pulls",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
        json={
            "title": f"{ticket.key}: {ticket.summary}",
            "head": ws.branch,
            "base": base,
            "body": body(ticket, out),
            "draft": True,
        },
    )
    reply.raise_for_status()
    return reply.json()["html_url"]
