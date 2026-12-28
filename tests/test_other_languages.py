"""agent.toml, and a repository that isn't Python."""

import shutil
import subprocess

import pytest

from jira_to_pr import settings
from jira_to_pr.gates import check
from jira_to_pr.workspace import Workspace


def test_a_setting_it_does_not_know(tmp_path):
    (tmp_path / "agent.toml").write_text("max_usdd = 3\n")
    with pytest.raises(ValueError, match="max_usdd"):
        settings.load(tmp_path)


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_a_node_project(tmp_path):
    (tmp_path / "agent.toml").write_text('test_command = ["node", "--test"]\ntest_files = ["*.test.js"]\n')
    (tmp_path / "add.js").write_text("exports.add = (a, b) => a - b;\n")
    old = "const t = require('node:test');\nconst a = require('node:assert');\nconst { add } = require('./add.js');\n"
    (tmp_path / "add.test.js").write_text(old + "t('zero', () => a.equal(add(1, 0), 1));\n")
    for command in (["init", "-q"], ["add", "-A"], ["-c", "user.name=x", "-c", "user.email=x@x", "commit", "-qm", "x"]):
        subprocess.run(["git", *command], cwd=tmp_path, check=True)
    ws = Workspace(tmp_path, "agent/test", settings.load(tmp_path))
    try:
        planned = {"add.js", "new.test.js"}
        ws.edit("add.js", "a - b", "a + b")
        ws.create("new.test.js", old + "t('sum', () => a.equal(add(2, 2), 4));\n")
        assert all(g.passed for g in check(ws, planned, ws.settings))
        ws.edit("new.test.js", "add(2, 2), 4", "add(2, 0), 2")
        assert [g.name for g in check(ws, planned, ws.settings) if not g.passed] == [
            "The new test fails on the old code"
        ]
    finally:
        ws.close()
