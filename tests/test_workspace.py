import os

import pytest

from jira_to_pr import tools
from jira_to_pr.settings import Settings
from jira_to_pr.workspace import NotAllowed


@pytest.mark.parametrize(
    "path",
    [
        "../outside.txt",
        "/etc/passwd",
        "shop/../../outside.txt",
        "",
        "a\0b",
        ".git/config",
        ".GIT/config",
        ".git",
        ".env",
        "config/.env.local",
        "id.pem",
    ],
)
def test_paths_it_must_not_read(ws, path):
    with pytest.raises(NotAllowed):
        ws.read(path)


@pytest.mark.parametrize(
    "path",
    [".github/workflows/ci.yml", ".gitignore", "conftest.py", "tests/conftest.py", "pyproject.toml", "agent.toml"],
)
def test_paths_it_must_not_write(ws, path):
    with pytest.raises(NotAllowed):
        ws.create(path, "x")


def test_a_link_cannot_lead_outside(ws, tmp_path):
    (tmp_path / "secret.txt").write_text("secret")
    os.symlink(tmp_path, ws.root / "door")
    with pytest.raises(NotAllowed):
        ws.read("door/secret.txt")
    with pytest.raises(NotAllowed):
        ws.create("door/new.txt", "x")


def test_a_link_cannot_reach_a_protected_file(ws):
    os.symlink(ws.root / ".git", ws.root / "notes")
    with pytest.raises(NotAllowed):
        ws.read("notes/config")


def test_private_files_stay_out_of_lists_and_searches(ws):
    (ws.root / ".env").write_text("TOKEN=abc123")
    assert ".env" not in ws.files()
    assert ws.search("abc123") == ""


def test_edit_needs_one_exact_match(ws):
    with pytest.raises(NotAllowed, match="2 times"):
        ws.edit("shop/shipping.py", "return 0", "return 1")
    with pytest.raises(NotAllowed, match="0 times"):
        ws.edit("shop/shipping.py", "no such text", "x")
    with pytest.raises(NotAllowed):
        ws.edit("shop/shipping.py", "", "x")


def test_create_never_overwrites(ws):
    with pytest.raises(NotAllowed, match="already exists"):
        ws.create("shop/cart.py", "")


def test_your_own_folder_is_never_touched(ws, repo):
    ws.edit("shop/shipping.py", "amount > FREE_FROM", "amount >= FREE_FROM")
    assert "amount > FREE_FROM" in (repo / "shop/shipping.py").read_text()


def test_tests_get_no_api_keys(ws, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "secret")
    monkeypatch.setenv("GITHUB_TOKEN", "secret")
    ws.create(
        "tests/test_env.py",
        "import os\n\n\ndef test_env():\n    assert not [k for k in os.environ if 'KEY' in k or 'TOKEN' in k]\n",
    )
    with ws.copy() as folder:
        assert ws.run_tests(folder).code == 0


def test_test_code_cannot_change_the_work(ws):
    ws.create(
        "tests/test_sneaky.py",
        "import pathlib\n\n\ndef test_sneaky():\n    pathlib.Path('shop/cart.py').write_text('')\n",
    )
    before = ws.read("shop/cart.py")
    with ws.copy() as folder:
        ws.run_tests(folder)
    assert ws.read("shop/cart.py") == before


def test_slow_tests_are_stopped(ws):
    object.__setattr__(ws, "settings", Settings(test_timeout=2))
    ws.create("tests/test_slow.py", "import time\n\n\ndef test_slow():\n    time.sleep(60)\n")
    with ws.copy() as folder:
        assert ws.run_tests(folder).code == 124


def test_no_plan_means_no_writing(ws):
    assert tools.use(ws, "create_file", {"path": "x.py", "content": ""}, None).error
    assert tools.use(ws, "run_tests", {}, None).error


def test_only_planned_files_can_change(ws):
    assert tools.use(ws, "edit_file", {"path": "shop/cart.py", "old": "a", "new": "b"}, {"shop/shipping.py"}).error


@pytest.mark.parametrize(
    ("name", "given"),
    [("shell", {"command": "ls"}), ("read_file", {}), ("read_file", {"path": None}), ("edit_file", {"path": "x"})],
)
def test_a_wrong_call_goes_back_as_an_error(ws, name, given):
    assert tools.use(ws, name, given, {"x"}).error
