"""The outside world, with the network replaced: Jira, GitHub and the Claude API."""

import json
import subprocess

import anthropic
import httpx2
import pytest

from jira_to_pr import cli, github, tickets
from jira_to_pr.agent import solve
from jira_to_pr.models import ClaudeModel, ScriptedModel, Usage, cost
from jira_to_pr.trace import Trace


def answer(handler):
    return httpx2.Client(transport=httpx2.MockTransport(handler))


def test_jira():
    adf = {
        "type": "doc",
        "content": [
            {
                "type": "paragraph",
                "content": [
                    {"type": "text", "text": "Shipping is "},
                    {"type": "text", "text": "wrong", "marks": [{"type": "strong"}]},
                ],
            },
            {
                "type": "bulletList",
                "content": [
                    {
                        "type": "listItem",
                        "content": [{"type": "paragraph", "content": [{"type": "text", "text": "exactly $50"}]}],
                    }
                ],
            },
        ],
    }

    def handler(request):
        assert request.url.path == "/rest/api/3/issue/SHOP-1" and request.headers["authorization"].startswith("Basic ")
        return httpx2.Response(200, json={"fields": {"summary": "S", "description": adf, "labels": ["agent-ready"]}})

    ticket = tickets.from_jira("SHOP-1", "https://x.atlassian.net/", "a@b.c", "t", answer(handler))
    assert ticket.description == "Shipping is wrong\n- exactly $50" and ticket.labels == ("agent-ready",)


@pytest.mark.parametrize("key", ["../../myself", "shop-1", "SHOP", "SHOP-1/../2"])
def test_a_key_that_is_not_a_key(key):
    with pytest.raises(ValueError, match="not a Jira key"):
        tickets.from_jira(key, "https://x.atlassian.net", "a", "b")


def test_an_empty_description():
    assert tickets.adf_to_text(None) == ""


def test_claude():
    asked = []

    def handler(request):
        asked.append(json.loads(request.content))
        return httpx2.Response(
            200,
            json={
                "id": "m",
                "type": "message",
                "role": "assistant",
                "model": "claude-sonnet-5-6",
                "stop_reason": "tool_use",
                "stop_sequence": None,
                "content": [
                    {"type": "thinking", "thinking": "hm", "signature": "sig"},
                    {"type": "tool_use", "id": "t1", "name": "read_file", "input": {"path": "a"}},
                ],
                "usage": {
                    "input_tokens": 1000,
                    "output_tokens": 100,
                    "cache_creation_input_tokens": 2000,
                    "cache_read_input_tokens": 3000,
                },
            },
        )

    client = anthropic.Anthropic(api_key="x", http_client=answer(handler))
    reply = ClaudeModel("claude-sonnet-5-6", client).reply("system", [{"role": "user", "content": "hi"}], [])
    assert reply.content[0] == {"type": "thinking", "thinking": "hm", "signature": "sig"}
    assert reply.content[1]["input"] == {"path": "a"} and reply.usage == Usage(1000, 100, 2000, 3000)
    assert cost("claude-sonnet-5-6", reply.usage) == pytest.approx(0.0083)
    assert asked[0]["model"] == "claude-sonnet-5-6" and asked[0]["system"] == "system"


def test_a_model_without_a_price():
    with pytest.raises(ValueError, match="No price"):
        ClaudeModel("some-new-model", object())


@pytest.mark.parametrize(
    "remote", ["git@github.com:acme/shop.git", "https://github.com/acme/shop", "https://github.com/acme/shop.git\n"]
)
def test_repo_name(remote):
    assert github.repo_name(remote) == "acme/shop"


def test_a_remote_that_is_not_github():
    with pytest.raises(ValueError, match="not on GitHub"):
        github.repo_name("https://example.com/acme/shop.git")


def test_pull_request(ws, tmp_path, monkeypatch):
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", "--quiet", str(remote)], check=True)
    ws.git("remote", "set-url", "origin", str(remote))
    monkeypatch.setattr(github, "repo_name", lambda _: "acme/shop")
    ticket = tickets.from_file(cli.EXAMPLES / "tickets" / "SHOP-1.json")
    script = cli.EXAMPLES / "replies" / "SHOP-1.json"
    out = solve(
        ticket,
        ws,
        ScriptedModel.from_file(script, "planner"),
        ScriptedModel.from_file(script, "worker"),
        ws.settings,
        Trace(),
    )
    sent = {}

    def handler(request):
        sent.update(json.loads(request.content), path=request.url.path)
        return httpx2.Response(201, json={"html_url": "https://github.com/acme/shop/pull/7"})

    assert github.open_draft(ticket, ws, out, "t", "main", answer(handler)).endswith("/pull/7")
    assert (
        sent["path"] == "/repos/acme/shop/pulls"
        and sent["draft"] is True
        and sent["base"] == "main"
        and sent["head"] == "agent/test"
    )
    assert "A person must review it" in sent["body"]
    names = subprocess.run(
        ["git", "diff", "--name-only", "agent/test~1", "agent/test"],
        cwd=remote,
        capture_output=True,
        text=True,
        check=True,
    )
    assert names.stdout.split() == ["shop/shipping.py", "tests/test_free_shipping.py"]


def test_the_label_is_required(monkeypatch, repo, capsys):
    monkeypatch.setattr(tickets, "from_jira", lambda *a: tickets.Ticket("SHOP-9", "s", "d", ()))
    for name in ("JIRA_URL", "JIRA_EMAIL", "JIRA_API_TOKEN"):
        monkeypatch.setenv(name, "x")
    assert cli.main(["run", "SHOP-9", "--repo", str(repo)]) == 2
    assert "agent-ready" in capsys.readouterr().err


def test_a_missing_key_is_named(monkeypatch, repo, capsys):
    monkeypatch.delenv("JIRA_URL", raising=False)
    assert cli.main(["run", "SHOP-9", "--repo", str(repo)]) == 2
    assert "JIRA_URL is not set" in capsys.readouterr().err


def test_demo(capsys):
    assert cli.main(["demo"]) == 0
    assert "All checks passed" in capsys.readouterr().out


def stub_models(monkeypatch, module):
    """Replace the real model with the demo script: the first one made is the planner, the second the worker."""
    script, made = cli.EXAMPLES / "replies" / "SHOP-1.json", []

    def make(name):
        made.append(name)
        return ScriptedModel.from_file(script, "planner" if len(made) % 2 else "worker")

    monkeypatch.setattr(module, "ClaudeModel", make)
    return made


@pytest.mark.parametrize(("typed", "pushed"), [("yes", True), ("no", False), ("", False)])
def test_nothing_is_pushed_without_a_yes(monkeypatch, repo, tmp_path, capsys, typed, pushed):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    made, calls = stub_models(monkeypatch, cli), []
    monkeypatch.setattr("builtins.input", lambda _: typed)
    monkeypatch.setattr(github, "open_draft", lambda *a, **k: calls.append(a) or "https://github.com/acme/shop/pull/7")
    ticket = str(cli.EXAMPLES / "tickets" / "SHOP-1.json")
    assert cli.main(["run", ticket, "--repo", str(repo), "--open-pr"]) == 0
    assert bool(calls) is pushed and made == ["claude-opus-5-6", "claude-sonnet-5-6"]
    assert ("pull/7" in capsys.readouterr().out) is pushed
    assert len(list((tmp_path / "runs").glob("SHOP-1-*.jsonl"))) == 1
