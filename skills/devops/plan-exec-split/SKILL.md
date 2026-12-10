---
name: plan-exec-split
description: "Run tool work in a warm separate executor session."
version: 1.0.0
author: Hermes Agent
license: MIT
platforms: [linux, macos]
metadata:
  hermes:
    tags: [plan, execution, cost, sessions]
    category: devops
    related_skills: [hermes-agent]
---

# Plan-Exec Split Skill

Splits a turn into a planner and an executor: the chat session plans, a second
warm session runs the tools. Tool traffic lands in the executor's context, so
the chat stays small and its prompt cache stays hot. It does not move a task to
another machine, and it does not replace delegation for code review lanes.

## When to Use

- The task needs many tool calls: file edits, builds, scrapes, long searches.
- The chat session is already large and the remaining work is mechanical.
- The chat model is expensive and a free model can execute.

Skip it for one-shot answers, and for work that needs the chat's own history
to reason correctly.

## Prerequisites

- A Hermes profile to execute in, by default `exec`. Create it once with
  `hermes profile create exec`, then set its `model.default`, its providers and
  `plugins.enabled: []`. A plugin loaded in that profile can hang a one-shot
  turn; keep it bare.
- A Go toolchain, because the helper builds itself on first use. Without Go the
  command exits 2 and prints the build hint.

## How to Run

```bash
hermes exec -w /path/to/project "Read plan.md and execute every step."
```

The command prints the executor's answer, then one spend line:

```
--- model=iceman-contributor-free in=15028 cache=14336 out=90 calls=2 cost=$0.0000
```

Session ids live per workdir in `<workdir>/.hermes/exec-session`. The next call
in that directory resumes the same session instead of starting cold; delete the
file to start fresh. `-p <profile>` picks a different executor profile.

## Quick Reference

- `hermes exec -w <dir> "<task>"` — one task, warm session, free lane.
- `-p <profile>` — executor profile, default `exec`.
- `-w <dir>` — workdir for the task and for the per-workdir session id.
- `<dir>/.hermes/exec-session` — persisted session id; remove for a cold start.
- Spend line fields: `model`, `in`, `cache`, `out`, `calls`, `cost`.

## Procedure

1. Write the plan into the workdir, for example `<dir>/.hermes/plan.md`, with
   numbered, verifiable steps a free model can follow without the chat history.
2. Run `hermes exec -w <dir> "<task>"` through `terminal`. Keep the task text
   self-contained: the executor cannot see the chat.
3. Read the spend line. `calls` above roughly six on a small plan means the
   plan was too vague; `cost` above zero means the executor profile points at a
   paid model.
4. Read the executor's answer and the artifacts it produced with `read_file`
   before reporting. The answer alone is a self-report.
5. For follow-up work in the same directory, run the command again: the session
   resumes and the file cache usually keeps the prefix warm.

## Pitfalls

- Tool paths resolve in the workdir passed with `-w`, not in the shell's own
  working directory. A wrong `-w` writes files somewhere unexpected.
- Resuming restores the workspace directory recorded in the session; pass `-w`
  again when the directory has moved.
- A resumed turn reuses the provider's prompt cache only while the system
  prompt is byte-identical. Changing the executor profile's config, its skills
  or the bundled-skills path invalidates the prefix, and the next turn pays
  full input tokens.
- A profile that does not exist makes the child fail; the error names the
  missing profile but not the cause.
- The executor cannot ask questions. An ambiguous plan produces a plausible
  wrong result instead of a question, so make each step checkable.

## Verification

- `hermes exec --help` lists `-w`, `-p` and the task argument.
- `--usage-file` output from a single run shows `"completed": true`,
  `"failed": false` and the model the executor actually used.
- A second run in the same workdir reports the same `session_id` and a lower
  `in` count than a cold start, which is the cache-hit proof.

## Ledger

Every `hermes exec` run appends one JSON line to
`<hermes home>/logs/exec-turns.jsonl` (`$HERMES_HOME`, else `~/.hermes`). The
task text is never logged — only its length (`task_chars`) and an 8-char hash
(`task_sha`). Each line also carries `ts`, `workdir`, `profile`, `session_id`,
`resumed`, `model`, `input_tokens`, `cache_read_tokens`, `output_tokens`,
`api_calls`, `cost_usd`, `duration_ms`, `exit_code` and `answer_chars`. A
logging failure never changes a run's exit code.

Report a few days of runs with:

```bash
.venv/bin/python scripts/exec_turn_report.py
```
