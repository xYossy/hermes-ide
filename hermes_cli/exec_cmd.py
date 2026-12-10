"""CLI subcommand: ``hermes exec`` — run ONE task in a separate warm executor
session so the chat session never absorbs the executor's tool traffic.

The production logic lives in the Go module ``internal/execturn``, executed as
the ``cmd/execturn`` binary (stdin JSON → stdout JSON). This module is the thin
wrapper: resolve/build the helper via :class:`gateway.gobuild.HelperBinary`,
send it one request, then print the child answer and spend summary.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys


_USAGE_EXIT = 2
_FAILURE_EXIT = 1


def _summary(result: dict) -> str:
    """Render the one-line spend report from the flattened Usage fields."""
    marker = {
        "free": "🟢 free-lane",
        "paid": "💸 paid",
    }.get(result.get("lane"), "· unknown")
    model = result.get("model") or "unknown"
    return (
        f"{marker} | "
        f"model={model} "
        f"in={result.get('input_tokens') or 0} "
        f"cache={result.get('cache_read_tokens') or 0} "
        f"out={result.get('output_tokens') or 0} "
        f"calls={result.get('api_calls') or 0} "
        f"cost=${float(result.get('estimated_cost_usd') or 0):.4f}"
    )


def cmd_exec(args: argparse.Namespace) -> int:
    """Entry point wired into the top-level argparse dispatcher."""
    from gateway.gobuild import HelperBinary

    helper = HelperBinary(
        module="execturn",
        sources=("execturn.go", "go.mod", "cmd/execturn/main.go"),
        build_target="./cmd/execturn",
        cache_dir="execturn",
        binary_stem="execturn",
        label="exec-turn helper",
        failure_hint="install Go 1.21+ so the helper can build",
    )
    binary = helper.get()
    if not binary:
        print(
            "hermes exec: the exec-turn helper is unavailable; "
            "install Go 1.21+ so the helper can build.",
            file=sys.stderr,
        )
        return _USAGE_EXIT

    request = {
        "task": " ".join(args.task),
        "workdir": args.workdir,
        "profile": args.profile,
        "hermes_bin": shutil.which("hermes") or os.path.abspath(sys.argv[0]),
        "usage_file": "",
    }
    try:
        proc = subprocess.run(
            [binary], input=json.dumps(request), capture_output=True, text=True
        )
    except OSError as exc:
        print(f"hermes exec: cannot start the helper: {exc}", file=sys.stderr)
        return _FAILURE_EXIT

    try:
        result = json.loads(proc.stdout) if proc.stdout.strip() else {}
    except json.JSONDecodeError:
        print(f"hermes exec: invalid helper output: {proc.stdout!r}", file=sys.stderr)
        return _FAILURE_EXIT

    answer = result.get("answer") or ""
    if answer:
        print(answer, end="" if answer.endswith("\n") else "\n")
    print(f"--- {_summary(result)}")
    return int(result.get("exit_code") or 0)


def build_exec_parser(subparsers) -> argparse.ArgumentParser:
    """Create the ``exec`` subparser and return it."""
    parser = subparsers.add_parser(
        "exec",
        help="Run one task in a separate warm executor session.",
        description="Run one task in a separate warm executor session",
    )
    parser.add_argument(
        "-w", "--workdir", default=os.getcwd(),
        help="Working directory for the task and its per-workdir session id (default: cwd).",
    )
    parser.add_argument(
        "-p", "--profile", default="exec",
        help="Hermes profile to run the task under (default: exec).",
    )
    parser.add_argument("task", nargs="+", help="Task text to run.")
    parser.set_defaults(func=cmd_exec)
    return parser


__all__ = ["build_exec_parser", "cmd_exec"]
