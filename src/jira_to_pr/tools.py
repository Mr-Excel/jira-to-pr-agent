"""The tools the model can ask for. There is no shell, no delete and no network."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .gates import tail
from .workspace import NotAllowed, Workspace

MAX_TEXT = 20_000


def _tool(name: str, description: str, **fields: str) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "input_schema": {
            "type": "object",
            "properties": {k: {"type": "string", "description": v} for k, v in fields.items()},
            "required": list(fields),
            "additionalProperties": False,
        },
    }


READ_TOOLS = [
    _tool("list_files", "List the files in the repository."),
    _tool("read_file", "Read one file.", path="Path from the top of the repository."),
    _tool("search", "Find exact text in all files. Returns file, line number and line.", text="Text to find."),
]

WRITE_TOOLS = [
    _tool(
        "edit_file",
        "Replace text in a file. The old text must appear exactly once.",
        path="A file from the plan.",
        old="Exact text to replace.",
        new="Text to put in its place.",
    ),
    _tool("create_file", "Create a new file.", path="A file from the plan.", content="The whole file."),
    _tool("run_tests", "Run the project's tests and see the result."),
]

SUBMIT_PLAN = {
    "name": "submit_plan",
    "description": "Hand over the plan. The worker can change only the files you list.",
    "input_schema": {
        "type": "object",
        "properties": {
            "cause": {
                "type": "string",
                "description": "Why the problem happens, or what is missing. Name the file and line.",
            },
            "steps": {"type": "string", "description": "What to change, in order."},
            "test": {"type": "string", "description": "A test that fails today and passes after the change."},
            "files": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Every file to change or create, tests included.",
            },
        },
        "required": ["cause", "steps", "test", "files"],
        "additionalProperties": False,
    },
}

FINISH = _tool(
    "finish",
    "Say the work is done. The harness then checks it and tells you if anything fails.",
    summary="What you changed and why, for the person who reviews it.",
)


@dataclass(frozen=True)
class Result:
    text: str
    error: bool = False
    done: Any = None  # set when this call ends the conversation


def use(ws: Workspace, name: str, given: dict[str, Any], planned: set[str] | None = None) -> Result:
    """Run one tool. A refusal goes back to the model as an error, so it can try something else."""
    try:
        match name:
            case "list_files":
                text = "\n".join(ws.files())
            case "read_file":
                text = ws.read(given["path"])
            case "search":
                text = ws.search(given["text"]) or "Nothing found."
            case "edit_file" | "create_file" | "run_tests" if planned is None:
                raise NotAllowed("You can only read. Hand over a plan with submit_plan.")
            case "edit_file":
                _in_plan(given["path"], planned)
                ws.edit(given["path"], given["old"], given["new"])
                text = "Saved."
            case "create_file":
                _in_plan(given["path"], planned)
                ws.create(given["path"], given["content"])
                text = "Saved."
            case "run_tests":
                with ws.copy() as folder:
                    run = ws.run_tests(folder)
                text = f"Exit code {run.code}\n{tail(run.output, 4000)}"
            case _:
                raise NotAllowed(f"There is no tool called {name!r}.")
    except NotAllowed as refusal:
        return Result(str(refusal), error=True)
    except (KeyError, TypeError, AttributeError) as wrong:
        return Result(f"The input for {name} is wrong: {wrong!r}", error=True)
    if len(text) > MAX_TEXT:
        text = text[:MAX_TEXT] + f"\n[Cut here. {len(text) - MAX_TEXT} more characters.]"
    return Result(text or "(empty)")


def _in_plan(path: str, planned: set[str]) -> None:
    if path not in planned:
        raise NotAllowed(f"{path!r} is not in the plan. You can change: {', '.join(sorted(planned))}.")
