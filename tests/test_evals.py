"""The hidden tests must fail on the untouched shop and pass on a known good fix. If not, the evaluation means nothing."""

import importlib.util
from pathlib import Path

import pytest

from jira_to_pr import cli
from jira_to_pr.models import ScriptedModel

spec = importlib.util.spec_from_file_location("evals_run", Path(__file__).parents[1] / "evals" / "run.py")
evals = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evals)

FIXES = {
    "SHOP-1": [("shop/shipping.py", "amount > FREE_FROM", "amount >= FREE_FROM")],
    "SHOP-2": [("shop/coupons.py", "COUPONS.get(code, 0)", "COUPONS.get(code.strip().upper(), 0)")],
    "SHOP-3": [("shop/coupons.py", "round(amount * percent / 100)", "(amount * percent + 50) // 100")],
    "SHOP-4": [
        (
            "shop/cart.py",
            "        self.items[sku] = (price, already",
            '        if already + quantity > 5:\n            raise CartError("At most 5.")\n        self.items[sku] = (price, already',
        )
    ],
    "SHOP-5": [
        (
            "shop/cart.py",
            "        del self.items[sku]",
            '        if sku not in self.items:\n            raise CartError("Not in the cart.")\n        del self.items[sku]',
        )
    ],
}


@pytest.mark.parametrize("key", FIXES)
def test_hidden_tests_tell_right_from_wrong(ws, key):
    assert not evals.correct(ws, key)
    for fix in FIXES[key]:
        ws.edit(*fix)
    assert evals.correct(ws, key)


def test_breaking_something_else_counts_as_wrong(ws):
    ws.edit(*FIXES["SHOP-1"][0])
    ws.edit("tests/test_shop.py", "assert cart.subtotal() == 3750", "assert cart.subtotal()")
    ws.edit("shop/cart.py", "already + quantity)", "quantity)")
    assert not evals.correct(ws, "SHOP-1")


def test_table():
    row = {"ticket": "S", "run": 1, "sent_back": 1, "replies": 5, "usd": 0.1, "reason": ""}
    text = evals.table(
        [row | {"checks": True, "done": True, "correct": True}, row | {"checks": False, "done": True, "correct": False}]
    )
    assert "| On | 1 | 1 | 0 | 1 | 1 | $0.100 |" in text and "| Off | 1 | 1 | 1 | 0 | 1 | $0.100 |" in text


def test_the_whole_evaluation(monkeypatch, tmp_path, capsys):
    """Only SHOP-1 has a script, so keep one ticket. With the checks off, the first "finish" is believed."""
    made = []

    def make(name):
        made.append(name)
        script = cli.EXAMPLES / "replies" / "SHOP-1.json"
        return ScriptedModel.from_file(script, "planner" if len(made) % 2 else "worker")

    (tmp_path / "tickets").mkdir()
    (tmp_path / "tickets" / "SHOP-1.json").write_text((cli.EXAMPLES / "tickets" / "SHOP-1.json").read_text())
    (tmp_path / "hidden").mkdir()
    (tmp_path / "hidden" / "SHOP-1.py").write_text((evals.HERE / "hidden" / "SHOP-1.py").read_text())
    monkeypatch.setattr(evals, "ClaudeModel", make)
    monkeypatch.setattr(evals, "EXAMPLES", tmp_path)
    monkeypatch.setattr(evals, "HERE", tmp_path)
    monkeypatch.setattr("sys.argv", ["run.py", "--runs", "1"])
    evals.main()
    shown = capsys.readouterr().out
    assert "| On | 1 | 1 | 0 | 1 | 2 | $0.000 |" in shown and "| Off | 1 | 1 | 0 | 1 | 0 | $0.000 |" in shown
