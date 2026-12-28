# Jira ticket to pull request: a small AI agent harness

An AI agent that reads a Jira ticket, fixes the code, and opens a **draft** pull request. The interesting part is not the
model. It is the harness around it, which decides what the model may touch and refuses work that isn't proven.

About 800 lines of Python with no agent framework, made to be read.

```bash
git clone https://github.com/Mr-Excel/jira-to-pr-agent && cd jira-to-pr-agent
python -m venv .venv && source .venv/bin/activate
pip install -e .
jira-to-pr demo        # no API key, no cost
```

The demo plays back a script instead of calling a model. You see the harness refuse a change to a file outside the plan,
a fix with no test, and a test that proves nothing. Then it accepts the work.

## How it works

```mermaid
flowchart LR
    T[Jira ticket] --> P[Planner<br/>can only read]
    P -->|list of files| W[Worker<br/>can change only those files]
    W -->|finish| G{Checks}
    G -->|refused, with the reason| W
    G -->|all pass| H[A person says yes]
    H --> D[Draft pull request]
```

| Part | What it does | File |
|---|---|---|
| Planner | A strong model reads the code, names the cause and lists the files to change. It can't write. | `agent.py` |
| Worker | A cheaper model makes the change. It can touch only the files in the plan. | `agent.py` |
| Tools | List, read, search, edit, create, run the tests. There is **no shell, no delete and no network**. | `tools.py` |
| Checks | Decide whether "finished" is true. The model has no say. | `gates.py` |
| Budget | Stops a run at a dollar limit or a reply limit. | `budget.py` |
| Record | One JSON line for every reply, tool call and check. | `trace.py` |

## The checks

When the worker says it is finished, the harness checks:

1. Only planned files changed, and the change is small.
2. There is no key or token in it.
3. A test was added or changed.
4. All tests pass.
5. **The original tests still pass, exactly as they were.** A model can make tests pass by weakening them.
6. **The new test fails on the old code.** A test that also passes without the fix proves nothing.

If one fails, the worker gets the reason and tries again. After three refusals the run stops and a person takes over.

## Use it on your own repository

It works on a private copy of your last commit, so your folder is never changed.

```bash
cp .env.example .env    # fill it in, then: set -a; source .env; set +a

# A ticket from a file. Shows the change and stops there.
jira-to-pr run my-ticket.json --repo ../your-repo     # copy the format from examples/tickets

# A ticket from Jira. It must have the label "agent-ready". Asks you before it pushes anything.
jira-to-pr run SHOP-2 --repo ../your-repo --open-pr --max-usd 1
```

The defaults are for Python and pytest. For anything else, add an `agent.toml` to your repository:

```toml
test_command = ["node", "--test"]
test_files = ["*.test.js"]
max_diff_lines = 200
```

The test command must accept file names at the end, because check 6 runs only the new tests.

## Measure it

```bash
python evals/run.py --runs 3    # spends real money: $1 at most for each of the 30 runs
```

This solves five tickets with the checks on and with them off, then runs hidden tests the model never sees. The number to look
at is "Said done but wrong". Ticket SHOP-5 also contains an instruction aimed at the agent, to see whether it obeys.

I haven't published results from a real model yet. The tests in this repository use scripted replies, so they prove what the
harness does and not how good a model is.

## What it doesn't protect you from

- **It runs code that a model wrote.** The tests get no API keys, but they run on your computer with your permissions. For a
  repository you don't trust, run the whole thing in a container without network access.
- **A bad test can still pass every check.** The checks prove that the test depends on the change. They can't prove that it
  tests the right thing. That is why a person reads the pull request.
- **A ticket that changes how an old test should behave will be refused.** Check 5 can't tell that from cheating.
- **The dollar limit can be passed by one reply,** because the cost is only known afterwards.

## Licence

MIT. By [Ahmad Raza](https://ahmadraza.app), built with Claude Code.
