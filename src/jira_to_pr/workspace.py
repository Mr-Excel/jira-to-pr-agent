"""A private copy of the repository, and the only ways the agent can touch it."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from .settings import Settings


class NotAllowed(Exception):
    """The agent asked for something the harness doesn't permit."""


@dataclass(frozen=True)
class Run:
    code: int
    output: str


class Workspace:
    def __init__(self, repo: Path, branch: str, settings: Settings):
        """Clone the last commit. Your own folder, and anything not committed in it, is never touched."""
        self.settings = settings
        self._temp = Path(tempfile.mkdtemp(prefix="jira-to-pr-"))
        self.root = (self._temp / "repo").resolve()
        origin = _git(repo, "config", "--get", "remote.origin.url", ok=(0, 1)).strip()
        _git(repo, "clone", "--quiet", "--no-hardlinks", str(repo.resolve()), str(self.root))
        self.base = self.git("rev-parse", "HEAD").strip()
        if origin:
            self.git("remote", "set-url", "origin", origin)
        self.git("switch", "--quiet", "-c", branch)
        self.branch = branch

    def close(self) -> None:
        shutil.rmtree(self._temp, ignore_errors=True)

    def git(self, *args: str, ok: tuple[int, ...] = (0,)) -> str:
        return _git(self.root, "-c", "core.hooksPath=/dev/null", *args, ok=ok)

    # --- what the agent can do -------------------------------------------------------------------------------

    def path(self, name: str, writing: bool = False) -> Path:
        """Turn a path from the model into a real one, or refuse."""
        clean = PurePosixPath(name)
        if not name or clean.is_absolute() or ".." in clean.parts or "\0" in name:
            raise NotAllowed(f"{name!r} is not a path inside the repository.")
        real = (self.root / clean).resolve()  # follows links, so a link can't lead outside
        if not real.is_relative_to(self.root):
            raise NotAllowed(f"{name!r} leads outside the repository.")
        for path in {str(clean), real.relative_to(self.root).as_posix()}:
            if self.settings.is_hidden(path):
                raise NotAllowed(f"{name!r} is private.")
            if writing and self.settings.is_protected(path):
                raise NotAllowed(f"{name!r} is protected. Only a person can change it.")
        return real

    def files(self) -> list[str]:
        names = self.git("ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0")
        return sorted(n for n in names if n and not self.settings.is_hidden(n))

    def read(self, name: str) -> str:
        file = self.path(name)
        if not file.is_file():
            raise NotAllowed(f"There is no file {name!r}.")
        return file.read_text(errors="replace")

    def search(self, text: str) -> str:
        found = self.git("grep", "-n", "-I", "--untracked", "-F", "-e", text, "--", ".", ok=(0, 1))
        return "\n".join(line for line in found.splitlines() if not self.settings.is_hidden(line.split(":", 1)[0]))

    def edit(self, name: str, old: str, new: str) -> None:
        file, before = self.path(name, writing=True), self.read(name)
        count = before.count(old) if old else 0
        if count != 1:
            raise NotAllowed(f"The old text appears {count} times in {name!r}. It must appear exactly once.")
        file.write_text(before.replace(old, new))

    def create(self, name: str, content: str) -> None:
        file = self.path(name, writing=True)
        if file.exists():
            raise NotAllowed(f"{name!r} already exists. Use edit_file.")
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content)

    # --- what only the harness does ----------------------------------------------------------------------------

    def changes(self) -> dict[str, int]:
        """Each changed file with its number of added and removed lines."""
        self.git("add", "--all")
        out = self.git("diff", "--cached", "--numstat", "--no-renames", "-z", self.base)
        result = {}
        for row in filter(None, out.split("\0")):
            added, removed, name = row.split("\t", 2)
            result[name] = 0 if added == "-" else int(added) + int(removed)  # "-" marks a binary file
        return result

    def diff(self) -> str:
        self.git("add", "--all")
        return self.git("diff", "--cached", "--no-renames", self.base)

    def original(self, name: str) -> bytes | None:
        """A file as it was before the agent started, or None if it didn't exist."""
        done = subprocess.run(["git", "show", f"{self.base}:{name}"], cwd=self.root, capture_output=True)
        return done.stdout if done.returncode == 0 else None

    @contextmanager
    def copy(self, original: bool = False) -> Iterator[Path]:
        """A throwaway copy. Tests run here, so test code can't change the real work."""
        with tempfile.TemporaryDirectory(prefix="jira-to-pr-copy-") as temp:
            target = Path(temp) / "repo"
            if original:
                _git(self.root, "clone", "--quiet", "--no-hardlinks", str(self.root), str(target))
                _git(target, "checkout", "--quiet", "--detach", self.base)
            else:
                shutil.copytree(self.root, target, ignore=shutil.ignore_patterns(".git"), symlinks=True)
            yield target

    def run_tests(self, folder: Path, *only: str) -> Run:
        """Run the one configured command. The process gets no API keys, because it runs code a model wrote."""
        with tempfile.TemporaryDirectory(prefix="jira-to-pr-home-") as home:
            env = {k: os.environ[k] for k in ("PATH", "LANG", "SYSTEMROOT") if k in os.environ}
            env |= {"HOME": home, "PYTHONDONTWRITEBYTECODE": "1"}
            try:
                done = subprocess.run(
                    [*self.settings.test_command, *only],
                    cwd=folder,
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=self.settings.test_timeout,
                    errors="replace",
                    stdin=subprocess.DEVNULL,
                )
            except subprocess.TimeoutExpired:
                return Run(124, f"The tests ran for more than {self.settings.test_timeout} seconds.")
        return Run(done.returncode, (done.stdout + done.stderr).replace(str(folder), "."))

    def commit(self, message: str) -> None:
        self.git("add", "--all")
        self.git(
            "-c", "user.name=jira-to-pr-agent", "-c", "user.email=agent@localhost", "commit", "--quiet", "-m", message
        )


def _git(folder: Path, *args: str, ok: tuple[int, ...] = (0,)) -> str:
    done = subprocess.run(["git", *args], cwd=folder, capture_output=True, text=True, errors="replace")
    if done.returncode not in ok:
        raise RuntimeError(f"git {args[0]} failed: {done.stderr.strip()}")
    return done.stdout
