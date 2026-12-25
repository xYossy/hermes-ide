"""Markdown handoff file for a clear-reaction (🧹) session reset.

The reset itself must never wait on a model call, so the file is written by a background task
scheduled after the transcript copy succeeds. A model failure still leaves a deterministic
transcript excerpt on disk.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from hermes_constants import get_hermes_home

logger = logging.getLogger("gateway.run")  # log-record parity with gateway/run.py

_ROW_CLIP_CHARS = 1200
_OTHER_SECTION = "## Handoff note"
_FALLBACK_MARKER = "unavailable (transcript fallback)"
_MODEL_LABEL_NO_PRIMARY = "auxiliary compression route"
_UNSAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9_.-]+")


def _content_text(content: Any) -> str:
    """Flatten OpenAI-style message content (str, block list, or None) to plain text."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, (list, tuple)):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                text = block.get("text")
                if text is None:
                    text = block.get("content")
                if isinstance(text, str):
                    parts.append(text)
                elif isinstance(text, list):
                    parts.append(_content_text(text))
            else:
                text = getattr(block, "text", None)
                if isinstance(text, str):
                    parts.append(text)
        return "\n".join(p for p in parts if p)
    return str(content)


def _tool_call_names(row: dict) -> list[str]:
    names: list[str] = []
    for call in row.get("tool_calls") or []:
        if not isinstance(call, dict):
            continue
        fn = call.get("function")
        name = fn.get("name") if isinstance(fn, dict) else None
        if not name:
            name = call.get("name")
        if name:
            names.append(str(name))
    return names


def transcript_excerpt(history, max_chars: int = 12000) -> str:
    """Role-labelled transcript excerpt bounded to *max_chars* (head third + tail)."""
    if not history:
        return ""
    rows: list[str] = []
    for row in history:
        if not isinstance(row, dict):
            continue
        role = str(row.get("role") or "").strip().lower()
        if role == "system":
            continue
        content = _content_text(row.get("content")).strip()
        if len(content) > _ROW_CLIP_CHARS:
            content = content[:_ROW_CLIP_CHARS].rstrip() + "…"
        if role == "user":
            label = "USER"
        elif role == "assistant":
            label = "ASSISTANT"
        elif role == "tool":
            name = row.get("tool_name") or row.get("name") or "tool"
            label = f"TOOL({name})"
        else:
            label = (role or "MESSAGE").upper()
        call_names = _tool_call_names(row) if role == "assistant" else []
        if not content and not call_names:
            continue
        body = f"{label}: {content}".rstrip()
        if call_names:
            body += f"\n[tool calls: {', '.join(call_names)}]"
        rows.append(body)
    text = "\n\n".join(rows)
    if max_chars is None or len(text) <= max_chars:
        return text
    marker = "\n\n… (earlier transcript rows omitted) …\n\n"
    if max_chars <= len(marker):
        return text[:max_chars]
    head_len = max_chars // 3
    tail_len = max_chars - head_len - len(marker)
    return text[:head_len].rstrip() + marker + text[-tail_len:].lstrip()


def load_free_models_state(home=None) -> Optional[dict]:
    """Read ``<home>/state/opencode-free-models.json``; None when missing or unusable."""
    try:
        root = Path(home) if home is not None else get_hermes_home()
        data = json.loads((root / "state" / "opencode-free-models.json").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _free_model_id(entry: Any) -> str:
    if isinstance(entry, str):
        return entry.strip()
    if isinstance(entry, dict):
        value = entry.get("id") or entry.get("model") or entry.get("name") or ""
        return str(value).strip()
    return ""


def free_models_section(state: Optional[dict]) -> str:
    """Markdown section listing the current OpenCode free-model snapshot."""
    lines = ["## Current OpenCode free models"]
    if not isinstance(state, dict):
        lines.append("- model-sync state snapshot not available")
        return "\n".join(lines)
    primary = _free_model_id(state.get("primary"))
    secondary = _free_model_id(state.get("secondary"))
    raw_free = state.get("free")
    free_ids = [_free_model_id(e) for e in raw_free] if isinstance(raw_free, list) else []
    seen: set[str] = set()
    if primary:
        lines.append(f"- {primary} (primary)")
        seen.add(primary)
    if secondary and secondary not in seen:
        lines.append(f"- {secondary} (fallback)")
        seen.add(secondary)
    for model_id in free_ids:
        if model_id and model_id not in seen:
            lines.append(f"- {model_id}")
            seen.add(model_id)
    updated = state.get("updated")
    lines.append(f"- state snapshot: {updated if updated not in (None, '') else 'unknown'}")
    return "\n".join(lines)


def _extract_response_text(response: Any) -> str:
    """Pull assistant text from SDK ChatCompletion, dict, or list-of-blocks shapes."""
    if response is None:
        return ""
    if isinstance(response, str):
        return response.strip()
    if isinstance(response, dict):
        choices = response.get("choices")
        if isinstance(choices, list) and choices:
            first = choices[0]
            if isinstance(first, dict):
                message = first.get("message")
                if isinstance(message, dict):
                    text = _content_text(message.get("content"))
                    if text.strip():
                        return text.strip()
                for key in ("text", "content"):
                    if first.get(key) is not None:
                        text = _content_text(first.get(key))
                        if text.strip():
                            return text.strip()
        for key in ("content", "text"):
            if response.get(key) is not None:
                text = _content_text(response.get(key))
                if text.strip():
                    return text.strip()
        return ""
    choices = getattr(response, "choices", None)
    if choices:
        first = choices[0]
        message = first.get("message") if isinstance(first, dict) else getattr(first, "message", None)
        if isinstance(message, dict):
            content = message.get("content")
        else:
            content = getattr(message, "content", None)
        if content is None and not isinstance(first, dict):
            content = getattr(first, "text", None)
        if content is not None:
            text = _content_text(content)
            if text.strip():
                return text.strip()
    for key in ("content", "text"):
        value = getattr(response, key, None)
        if value is not None:
            text = _content_text(value)
            if text.strip():
                return text.strip()
    return ""


def _strip_outer_fence(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```") and stripped.endswith("```") and len(stripped) > 6:
        lines = stripped.splitlines()
        if len(lines) >= 2:
            return "\n".join(lines[1:-1]).strip()
    return stripped


def _safe_session_component(session_id: str) -> str:
    cleaned = _UNSAFE_FILENAME_RE.sub("_", str(session_id or "")).strip("._")
    return cleaned or "session"


def _build_prompt(excerpt: str) -> list[dict]:
    return [
        {
            "role": "system",
            "content": (
                "Write a concise Markdown handoff note for the next assistant session. "
                "Use only facts present in the transcript excerpt. Use exactly these four "
                "section headings in this order: \"## Goal\", \"## Current state\", "
                "\"## Decisions\", \"## Open questions / next steps\". "
                "Stay under 300 words, write in the conversation's language, and do not "
                "wrap the answer in an outer code fence."
            ),
        },
        {"role": "user", "content": f"Transcript excerpt:\n\n{excerpt}"},
    ]


def _atomic_write(path: Path, text: str) -> None:
    parent = path.parent
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        os.chmod(parent, 0o700)
    except OSError:
        pass
    fd, tmp_name = tempfile.mkstemp(dir=str(parent), prefix=".handoff-", suffix=".tmp")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
        os.chmod(path, 0o600)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


async def generate_handoff_file(
    history,
    *,
    new_session_id: str,
    prior_session_id: str = "",
    home=None,
    caller=None,
) -> Optional[Path]:
    """Write one Markdown handoff file for a clear-reaction reset; return its path."""
    excerpt = transcript_excerpt(history)
    if not excerpt.strip():
        return None
    root = Path(home) if home is not None else get_hermes_home()
    state = load_free_models_state(root)
    primary = ""
    if isinstance(state, dict):
        candidate = state.get("primary")
        if isinstance(candidate, str) and candidate.strip():
            primary = candidate.strip()
    route_kwargs: dict[str, Any] = {}
    if primary:
        route_kwargs["provider"] = "ocgo-free"
        route_kwargs["model"] = primary
    if caller is None:
        from agent.auxiliary_client import async_call_llm as caller
    note = ""
    model_label = primary or _MODEL_LABEL_NO_PRIMARY
    try:
        response = await caller(
            task="compression",
            messages=_build_prompt(excerpt),
            temperature=0.2,
            max_tokens=1200,
            timeout=90,
            **route_kwargs,
        )
        note = _strip_outer_fence(_extract_response_text(response))
    except Exception:
        note = ""
        logger.warning("Clear handoff model call failed (model: %s); using transcript fallback",
                       primary or "compression")
    if not note:
        note = f"_Model handoff unavailable (transcript fallback)._\n\n{excerpt}"
        model_label = _FALLBACK_MARKER
    now = datetime.now().astimezone()
    stamp = now.strftime("%Y-%m-%d %H:%M %Z") or now.strftime("%Y-%m-%d %H:%M %z")
    filename = f"{now.strftime('%Y%m%d-%H%M%S')}-handoff-{_safe_session_component(new_session_id)}.md"
    path = root / "handoffs" / filename
    lines = [
        f"# Session Handoff — {stamp}",
        "",
        f"- new session: `{new_session_id}`",
    ]
    if prior_session_id:
        lines.append(f"- prior session: `{prior_session_id}`")
    lines.extend([
        "- trigger: 🧹 clear-reaction reset",
        f"- model: `{model_label}`",
        "",
        free_models_section(state),
        "",
        _OTHER_SECTION,
        note,
        "",
    ])
    try:
        _atomic_write(path, "\n".join(lines))
    except Exception:
        logger.warning("Clear handoff file write failed under %s", root / "handoffs")
        return None
    logger.info("Clear handoff written: %s (model: %s)", path, model_label)
    return path


def _trim_background_tasks(tasks: set) -> None:
    if len(tasks) > 64:
        for done in [t for t in list(tasks) if t.done()]:
            tasks.discard(done)


def schedule_clear_handoff_file(
    runner,
    *,
    prior_session_id: str,
    new_session_id: str,
    history,
) -> None:
    """Fire-and-forget the handoff file write on the running loop."""
    task = asyncio.get_running_loop().create_task(
        generate_handoff_file(
            history,
            new_session_id=new_session_id,
            prior_session_id=prior_session_id,
        )
    )
    retain = getattr(runner, "_retain_background_task", None)
    tasks = getattr(runner, "_background_tasks", None)
    if not isinstance(tasks, set):
        tasks = set()
        try:
            runner._background_tasks = tasks
        except Exception:
            pass
    if callable(retain):
        retain(task)
    else:
        _trim_background_tasks(tasks)
        tasks.add(task)
        task.add_done_callback(tasks.discard)

    def _done(done_task: asyncio.Task) -> None:
        if callable(retain):
            tasks.discard(done_task)
        if done_task.cancelled():
            return
        try:
            exc = done_task.exception()
        except Exception:
            exc = None
        if exc is not None:
            logger.warning("Clear handoff background task failed: %s", type(exc).__name__)

    task.add_done_callback(_done)
