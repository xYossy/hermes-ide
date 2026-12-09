"""Tests for the OpenCode delegate transport."""

import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import tools.opencode_agent_tool as oc
from tools.opencode_agent_tool import (
    _handle_delegate_opencode_agent,
    check_opencode_requirements,
    normalize_opencode_model,
    resolve_opencode_binary,
)


@pytest.fixture(autouse=True)
def _isolated_default_model(tmp_path, monkeypatch):
    """The default model comes from env plus a host state file; both leak into

    a bare ``normalize_opencode_model("")``. Pin the fallback so the test asserts
    the code path, not this machine's free-model state."""
    monkeypatch.delenv("OPENCODE_DELEGATE_MODEL", raising=False)
    monkeypatch.setattr(oc, "STATE_FILE", tmp_path / "no-state.json")


def _event(typ, **part_kw):
    part = {"type": typ}
    part.update(part_kw)
    return json.dumps({"type": typ, "part": part, "sessionID": "ses_test", "timestamp": 1})


def test_normalize_model():
    assert normalize_opencode_model("iceman-contributor-free") == "opencode-go/iceman-contributor-free"
    assert normalize_opencode_model("opencode-go/subq-savant-1.4-free") == "opencode-go/subq-savant-1.4-free"
    assert normalize_opencode_model("opencode/big-pickle") == "opencode/big-pickle"
    assert normalize_opencode_model("") == "opencode-go/subq-savant-1.4-free"
    assert normalize_opencode_model(None) == "opencode-go/subq-savant-1.4-free"


def test_resolve_binary_finds_on_path():
    found = resolve_opencode_binary()
    assert found is not None and found.endswith("opencode")
    assert check_opencode_requirements() is True


def _fake_stream(events, calls, returncode=0):
    def _fake_run_and_stream(cmd, *args, **kwargs):
        calls.append(cmd)
        log_text = "".join(e + "\n" for e in events)
        log_dir = Path(kwargs.get("log_dir") or args[1])
        run_timestamp = kwargs.get("run_timestamp") or args[2]
        on_spawn = kwargs.get("on_spawn")
        log_dir.mkdir(parents=True, exist_ok=True)
        log_path = log_dir / f"{run_timestamp}-123.jsonl"
        log_path.write_text(log_text)
        if on_spawn is not None:
            on_spawn(log_path)
        return (None, str(log_path), log_text, 0.1, returncode)
    return _fake_run_and_stream


def test_handle_success_writes_receipt_and_summary(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    events = [
        _event("step_start"),
        _event("text", text="did the thing"),
        _event("step_finish", tokens={"total": 10}, cost=0),
        _event("text", text="all done"),
    ]
    calls = []
    with patch.object(oc, "resolve_opencode_binary", return_value="/bin/opencode"), \
         patch.object(oc, "_run_and_stream", side_effect=_fake_stream(events, calls)):
        out = json.loads(_handle_delegate_opencode_agent(
            {"task": "do it", "workdir": str(tmp_path), "model": "iceman-contributor-free"},
            session_id="sess1", tool_call_id="call1",
        ))
    assert out["success"] is True
    assert "did the thing" in out["final_report"]
    assert "all done" in out["final_report"]
    assert out["models_used"] == ["opencode-go/iceman-contributor-free"]
    assert out["cost_usd"] == 0.0
    assert Path(out["log_path"]).exists()
    receipts = list((tmp_path / "opencode-runs" / "receipts").glob("*.json"))
    assert len(receipts) == 1
    receipt = json.loads(receipts[0].read_text())
    assert receipt["harness"] == "opencode"
    assert receipt["model"] == "opencode-go/iceman-contributor-free"
    cmd = calls[0]
    assert "--model" in cmd and "opencode-go/iceman-contributor-free" in cmd
    assert "--format" in cmd and "json" in cmd


def test_handle_failure_is_reported_not_raised(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    calls = []
    with patch.object(oc, "resolve_opencode_binary", return_value="/bin/opencode"), \
         patch.object(oc, "_run_and_stream", side_effect=_fake_stream([], calls, returncode=2)):
        out = json.loads(_handle_delegate_opencode_agent(
            {"task": "boom", "workdir": str(tmp_path)}
        ))
    assert out["success"] is False
    assert out["models_used"] == ["opencode-go/subq-savant-1.4-free"]


def test_long_goal_spilled_to_brief_file(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    calls = []
    events = [_event("step_finish", tokens={}, cost=0), _event("text", text="ok")]
    long_goal = "x" * 5000
    with patch.object(oc, "resolve_opencode_binary", return_value="/bin/opencode"), \
         patch.object(oc, "_run_and_stream", side_effect=_fake_stream(events, calls)):
        out = json.loads(_handle_delegate_opencode_agent(
            {"task": long_goal, "workdir": str(tmp_path), "description": "long thing"}
        ))
    assert out["success"] is True
    brief = tmp_path / ".hermes-opencode-brief.md"
    assert brief.exists() and "x" * 100 in brief.read_text()
    assert ".hermes-opencode-brief.md" in calls[0][-1]
