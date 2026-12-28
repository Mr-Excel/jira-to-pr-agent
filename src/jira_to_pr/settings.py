"""Everything you can tune, in one place."""

from __future__ import annotations

import sys
import tomllib
from dataclasses import dataclass, fields
from fnmatch import fnmatch
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    # Models. A strong model plans once; a cheaper one does the longer editing work.
    planner_model: str = "claude-opus-5-6"
    worker_model: str = "claude-sonnet-5-6"

    # Limits for one ticket.
    max_usd: float = 2.00
    max_replies: int = 40
    max_finishes: int = 3
    max_files: int = 6
    max_diff_lines: int = 300

    # The only command that ever runs. The model can't change it or add to it.
    test_command: tuple[str, ...] = (sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider")
    test_timeout: int = 120
    test_files: tuple[str, ...] = ("tests/*.py", "tests/**/*.py", "test_*.py")

    # The model can read these files but never change them: they decide how the work is judged.
    protected: tuple[str, ...] = (
        ".github/*",
        ".gitignore",
        ".gitattributes",
        "conftest.py",
        "*/conftest.py",
        "pyproject.toml",
        "pytest.ini",
        "setup.cfg",
        "tox.ini",
        "agent.toml",
        "*.lock",
    )
    # The model can't even read these.
    hidden: tuple[str, ...] = (".git", ".git/*", ".env", ".env.*", "*/.env", "*/.env.*", "*.pem", "*.key")

    # A ticket from Jira must carry this label, so a person decides which tickets the agent may take.
    jira_label: str = "agent-ready"

    def is_test(self, path: str) -> bool:
        return any(fnmatch(path, p) for p in self.test_files)

    # Lower case, because .GIT and .git are the same folder on a Mac or on Windows.
    def is_protected(self, path: str) -> bool:
        return any(fnmatch(path.lower(), p.lower()) for p in self.protected)

    def is_hidden(self, path: str) -> bool:
        return any(fnmatch(path.lower(), p.lower()) for p in self.hidden)


def load(repo: Path) -> Settings:
    """Defaults, plus anything the repository sets in agent.toml."""
    file = repo / "agent.toml"
    if not file.is_file():
        return Settings()
    given = tomllib.loads(file.read_text())
    unknown = set(given) - {f.name for f in fields(Settings)}
    if unknown:
        raise ValueError(f"agent.toml has settings I don't know: {', '.join(sorted(unknown))}")
    return Settings(**{k: tuple(v) if isinstance(v, list) else v for k, v in given.items()})
