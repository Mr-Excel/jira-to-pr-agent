import json
from dataclasses import replace

import pytest

from jira_to_pr import cli, tickets
from jira_to_pr.agent import solve
from jira_to_pr.models import Reply, ScriptedModel, Usage
from jira_to_pr.trace import Trace

TICKET = tickets.from_file(cli.EXAMPLES / "tickets" / "SHOP-1.json")
SCRIPT = json.loads((cli.EXAMPLES / "replies" / "SHOP-1.json").read_text())
FINISH = [{"name": "finish", "input": {"summary": "done"}}]


def go(ws, worker, planner=None, **kwargs):
    trace = Trace()
    out = solve(TICKET, ws, ScriptedModel(planner or SCRIPT["planner"]), worker, ws.settings, trace, **kwargs)
    return out, trace


def plan(**change):
    return [[{"name": "submit_plan", "input": SCRIPT["planner"][-1][0]["input"] | change}]]


def test_the_demo_script(ws):
    out, trace = go(ws, ScriptedModel(SCRIPT["worker"]))
    assert out.ok and out.refused == 2 and out.replies == 10
    assert "amount >= FREE_FROM" in out.diff and "shop/cart.py" not in out.diff
    assert [e["name"] for e in trace.events if e["kind"] == "tool" and e["error"]] == ["edit_file", "finish", "finish"]


def test_the_checks_give_up_after_three_tries(ws):
    out, _ = go(ws, ScriptedModel([FINISH] * 5))
    assert not out.ok and out.refused == 3 and "3 times" in out.reason


def test_without_checks_it_believes_the_model(ws):
    out, _ = go(ws, ScriptedModel([FINISH]), use_gates=False)
    assert out.ok and out.diff == ""


def test_an_edit_after_finish_in_the_same_reply_is_ignored(ws):
    good = [c for reply in SCRIPT["worker"] for c in reply if c["name"] != "finish"]
    late = {"name": "edit_file", "input": {"path": "shop/shipping.py", "old": "STANDARD = 499", "new": "STANDARD = 0"}}
    out, _ = go(ws, ScriptedModel([[*good, *FINISH, late]]))
    assert out.ok and "STANDARD = 0" not in out.diff


@pytest.mark.parametrize(
    "change",
    [
        {"files": ["shop/shipping.py"]},  # no test
        {"files": ["shop/shipping.py", "tests/test_a.py", ".github/workflows/ci.yml"]},
        {"files": ["../x.py", "tests/test_a.py"]},
        {"files": [f"f{i}.py" for i in range(9)] + ["tests/test_a.py"]},
        {"files": None},
    ],
)
def test_plans_it_refuses(ws, change):
    planner = ScriptedModel(plan(**change) + plan())
    trace = Trace()
    with pytest.raises(RuntimeError, match="no more replies"):  # the worker has no script; the plan is what matters
        solve(TICKET, ws, planner, ScriptedModel([]), ws.settings, trace)
    assert [e["error"] for e in trace.events if e["kind"] == "tool"] == [True, False]


class Expensive:
    name = "claude-opus-5-6"

    def __init__(self, stop="tool_use"):
        self.stop = stop

    def reply(self, system, messages, tools):
        return Reply(
            [{"type": "tool_use", "id": "1", "name": "list_files", "input": {}}], self.stop, Usage(input=100_000)
        )


def test_the_spending_limit(ws):
    ws.settings = replace(ws.settings, max_usd=1.0)
    out, _ = go(ws, Expensive())  # $0.40 a reply
    assert not out.ok and "limit" in out.reason and out.usd == pytest.approx(1.2)


def test_the_reply_limit(ws):
    ws.settings = replace(ws.settings, max_replies=5)
    out, _ = go(ws, ScriptedModel([[{"name": "list_files", "input": {}}]] * 9))
    assert not out.ok and out.replies == 5


@pytest.mark.parametrize("stop", ["refusal", "max_tokens", "model_context_window_exceeded"])
def test_a_model_that_stops_early(ws, stop):
    out, _ = go(ws, Expensive(stop))
    assert not out.ok and stop in out.reason


def test_a_reply_without_tools_gets_a_reminder(ws):
    class Talker(ScriptedModel):
        def reply(self, system, messages, tools):
            if self.count == 0:
                self.count += 1
                self.replies.insert(0, [])
                return Reply([{"type": "text", "text": "Let me think."}], "end_turn", Usage())
            if self.count == 1:
                assert (
                    messages[-1] == {"role": "user", "content": messages[-1]["content"]}
                    and "tools" in messages[-1]["content"]
                )
            return super().reply(system, messages, tools)

    out, _ = go(ws, Talker(SCRIPT["worker"]))
    assert out.ok


def test_every_tool_call_gets_exactly_one_answer(ws):
    seen = []

    class Watcher(ScriptedModel):
        def reply(self, system, messages, tools):
            seen[:] = messages
            return super().reply(system, messages, tools)

    go(ws, Watcher(SCRIPT["worker"]))
    for asked, answered in zip(seen[1::2], seen[2::2], strict=True):
        assert [b["id"] for b in asked["content"]] == [b["tool_use_id"] for b in answered["content"]]
