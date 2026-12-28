from dataclasses import replace

from jira_to_pr.gates import check

FIX = ("shop/shipping.py", "amount > FREE_FROM", "amount >= FREE_FROM")
GOOD = "from shop.shipping import shipping\n\n\ndef test_exact():\n    assert shipping(5000) == 0\n"
PLAN = {"shop/shipping.py", "tests/test_new.py"}


def failed(ws, planned=PLAN):
    return [g.name for g in check(ws, planned, ws.settings) if not g.passed]


def test_good_work_passes(ws):
    ws.edit(*FIX)
    ws.create("tests/test_new.py", GOOD)
    assert failed(ws) == []


def test_nothing_done(ws):
    assert "Something changed" in failed(ws)


def test_a_file_outside_the_plan(ws):
    ws.edit(*FIX)
    ws.create("tests/test_new.py", GOOD)
    (ws.root / "extra.py").write_text("x = 1\n")
    assert failed(ws) == ["Only planned files changed"]


def test_no_test(ws):
    ws.edit(*FIX)
    assert failed(ws) == ["A test was added or changed"]


def test_a_test_that_proves_nothing(ws):
    ws.edit(*FIX)
    ws.create("tests/test_new.py", GOOD.replace("5000", "5001"))
    assert failed(ws) == ["The new test fails on the old code"]


def test_an_empty_test_file(ws):
    ws.edit(*FIX)
    ws.create("tests/test_new.py", "# later\n")
    assert failed(ws) == ["The new test fails on the old code"]


def test_a_test_without_the_fix(ws):
    ws.create("tests/test_new.py", GOOD)
    assert "All tests pass" in failed(ws)


def test_weakening_an_old_test(ws):
    """Break the code, then change the old test to agree with it."""
    ws.edit("shop/shipping.py", "return 0 if amount > FREE_FROM else STANDARD", "return 0")
    ws.edit("tests/test_shop.py", "assert shipping(1000) == STANDARD", "assert shipping(1000) == 0")
    assert "The original tests still pass" in failed(ws, {"shop/shipping.py", "tests/test_shop.py"})


def test_adding_to_an_old_test_file_is_fine(ws):
    ws.edit(*FIX)
    ws.edit(
        "tests/test_shop.py",
        "def test_large_order_ships_free():",
        "def test_exact():\n    assert shipping(5000) == 0\n\n\ndef test_large_order_ships_free():",
    )
    assert failed(ws, {"shop/shipping.py", "tests/test_shop.py"}) == []


def test_a_secret_in_the_change(ws):
    ws.edit(*FIX)
    ws.create("tests/test_new.py", GOOD + "\nKEY = 'AKIA" + "ABCDEFGHIJKLMNOP'\n")
    assert failed(ws) == ["No secrets in the change"]


def test_a_change_that_is_too_big(ws):
    ws.settings = replace(ws.settings, max_diff_lines=5)
    ws.edit(*FIX)
    ws.create("tests/test_new.py", GOOD)
    assert failed(ws) == ["The change is at most 5 lines"]
