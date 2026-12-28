"""Read a ticket from Jira Cloud or from a JSON file."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import httpx2


@dataclass(frozen=True)
class Ticket:
    key: str
    summary: str
    description: str
    labels: tuple[str, ...] = field(default=())

    def as_text(self) -> str:
        return f"{self.key}: {self.summary}\n\n{self.description}".strip()


def from_file(path: Path) -> Ticket:
    data = json.loads(path.read_text())
    return Ticket(data["key"], data["summary"], data["description"], tuple(data.get("labels", ())))


def from_jira(key: str, url: str, email: str, token: str, client: httpx2.Client | None = None) -> Ticket:
    if not re.fullmatch(r"[A-Z][A-Z0-9_]+-\d+", key):
        raise ValueError(f"{key!r} is not a Jira key such as SHOP-1")
    client = client or httpx2.Client(timeout=30)
    reply = client.get(
        f"{url.rstrip('/')}/rest/api/3/issue/{key}",
        params={"fields": "summary,description,labels"},
        auth=(email, token),
        headers={"Accept": "application/json"},
    )
    reply.raise_for_status()
    fields = reply.json()["fields"]
    return Ticket(key, fields["summary"], adf_to_text(fields.get("description")), tuple(fields.get("labels", ())))


def adf_to_text(node: dict | None) -> str:
    """Jira Cloud sends descriptions as a tree (Atlassian Document Format). Keep the words and the line breaks."""
    if not node:
        return ""

    def walk(n: dict) -> str:
        kind = n.get("type")
        if kind == "text":
            return n.get("text", "")
        if kind == "hardBreak":
            return "\n"
        if kind in ("mention", "emoji", "status", "date"):
            attrs = n.get("attrs", {})
            return str(attrs.get("text") or attrs.get("shortName") or attrs.get("timestamp") or "")
        inside = "".join(walk(c) for c in n.get("content", ()))
        if kind == "listItem":
            return "- " + inside.strip() + "\n"
        if kind in ("paragraph", "heading", "codeBlock", "blockquote", "tableRow"):
            return inside + "\n"
        if kind in ("tableCell", "tableHeader"):
            return inside.strip() + " | "
        return inside

    return re.sub(r"\n{3,}", "\n\n", walk(node)).strip()
