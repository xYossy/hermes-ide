"""Persist the native progress bubble across turns of a running /goal.

A running ``/goal`` should render as one live bar in Discord across every turn
of the run. This module is the durable (state_meta) glue for that: it records
the goal's bubble message id on turn 1 and hands it back as the next turn's
initial ``progress_msg_id``, and it is the one place that knows how to keep
that id out of the end-of-turn cleanup delete list.

Everything here is fail-open: no goal, no state_meta row, missing DB, or any
exception leaves today's behavior untouched.
"""

from __future__ import annotations

import json
import logging
import unicodedata
from typing import Any, Optional, Tuple

logger = logging.getLogger("gateway.goal_bar")

GOAL_BUBBLE_PREFIX = "goal_bubble:"

# A bubble is only carried inside the run it was born in. Adopting an older one
# parks the bar somewhere up the thread (or on a dead message), and every step
# that cannot edit it becomes its own message.
GOAL_BUBBLE_MAX_AGE_HOURS = 2.0

HELD_LINE_PREFIX = "◆ "
HELD_LINE_LIMIT = 200
NOTICE_LIMIT = 300


def _bubble_scope(session_id: Any):
    """Return the goal state when a stored bubble may still be carried, else None."""
    if not session_id:
        return None
    try:
        from hermes_cli.goals import goal_idle_hours, load_goal
    except Exception:
        return None
    try:
        state = load_goal(str(session_id))
    except Exception:
        return None
    if state is None or getattr(state, "status", None) != "active":
        return None
    try:
        if goal_idle_hours(state) > GOAL_BUBBLE_MAX_AGE_HOURS:
            return None
    except Exception:
        return None
    return state


def goal_bubble_key(session_id: Any) -> str:
    return f"{GOAL_BUBBLE_PREFIX}{session_id}" if session_id else ""




def _session_db():
    try:
        from hermes_cli.goals import _get_session_db

        return _get_session_db()
    except Exception:
        return None


def _goal_active(session_id: Any) -> bool:
    if not session_id:
        return False
    try:
        from hermes_cli.goals import load_goal

        state = load_goal(str(session_id))
    except Exception:
        return False
    if state is None:
        return False
    try:
        return getattr(state, "status", None) in ("active", "paused")
    except Exception:
        return False


def goal_active(session_id: Any) -> bool:
    return _goal_active(session_id)


def goal_running(session_id: Any) -> bool:
    """True only while a goal is actively running (status exactly "active")."""
    if not session_id:
        return False
    try:
        from hermes_cli.goals import load_goal

        state = load_goal(str(session_id))
    except Exception:
        return False
    if state is None:
        return False
    try:
        return getattr(state, "status", None) == "active"
    except Exception:
        return False

def load_goal_bubble(session_id: Any, chat_id: Any = None) -> Optional[Tuple[str, str]]:
    """Return ``(chat_id, message_id)`` for the stored bubble, or ``None``."""
    if not session_id:
        return None
    db = _session_db()
    if db is None:
        return None
    try:
        raw = db.get_meta(goal_bubble_key(session_id))
    except Exception:
        return None
    if not raw:
        return None
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except Exception:
        # Fall back to "chat_id|message_id" string form.
        if isinstance(raw, str) and "|" in raw:
            parts = raw.split("|", 1)
            return (parts[0], parts[1])
        return None
    if not isinstance(data, dict):
        return None
    cid = data.get("chat_id")
    mid = data.get("message_id")
    if cid in (None, "") or mid in (None, ""):
        return None
    if chat_id not in (None, "") and str(cid) != str(chat_id):
        return None
    return (str(cid), str(mid))


def load_goal_bubble_message_id(session_id: Any, chat_id: Any = None) -> Optional[str]:
    res = load_goal_bubble(session_id, chat_id=chat_id)
    if res is None:
        return None
    return res[1]


def goal_bubble_message_id(session_id: Any = None, *, session_key: Any = None,
                           chat_id: Any = None, **_kw) -> Optional[str]:
    sid = session_id if session_id is not None else session_key
    if sid is None:
        return None
    res = load_goal_bubble(sid, chat_id=chat_id)
    if res is None:
        return None
    return res[1]


def save_goal_bubble(session_id: Any, chat_id: Any, message_id: Any) -> bool:
    if not session_id or chat_id in (None, "") or message_id in (None, ""):
        return False
    if not _goal_active(session_id):
        return False
    db = _session_db()
    if db is None:
        return False
    try:
        db.set_meta(goal_bubble_key(session_id), json.dumps({"chat_id": str(chat_id), "message_id": str(message_id)}))
        return True
    except Exception:
        logger.debug("goal_bar: set_meta failed", exc_info=True)
        return False


def remember_goal_bubble(*, session_key: Any = None, session_id: Any = None,
                         chat_id: Any = None, message_id: Any = None, **_kw) -> bool:
    sid = session_id if session_id is not None else session_key
    if sid is None:
        return False
    # Only remember when a goal is active for the session.
    if not _goal_active(sid):
        return False
    return save_goal_bubble(sid, chat_id, message_id)


def clear_goal_bubble(session_id: Any = None, *, session_key: Any = None, **_kw) -> None:
    sid = session_id if session_id is not None else session_key
    if not sid:
        return
    db = _session_db()
    if db is None:
        return
    try:
        db.set_meta(goal_bubble_key(sid), "")
    except Exception:
        logger.debug("goal_bar: clear failed", exc_info=True)


def adopt_goal_bubble(*, session_key: Any = None, session_id: Any = None,
                      chat_id: Any = None, **_kw) -> Optional[str]:
    """Return the stored bubble message id to adopt, or None (fail-open)."""
    sid = session_id if session_id is not None else session_key
    if _bubble_scope(sid) is None:
        # A row left over from an ended or stale run would later point at a dead
        # message (edits fail, every step becomes its own message). Drop it here.
        if sid and load_goal_bubble(sid) is not None:
            clear_goal_bubble(sid)
        return None
    res = load_goal_bubble(sid, chat_id=chat_id)
    if res is None:
        return None
    return res[1]


def filter_goal_bubble_ids(session_id: Any, ids: list) -> list:
    """Return ``ids`` with the goal bubble id removed (if present)."""
    if not ids:
        return list(ids) if ids is not None else []
    bubble = goal_bubble_message_id(session_id)
    if bubble is None:
        # Also consult _goal_keeps path via load_goal_bubble without chat.
        try:
            res = load_goal_bubble(session_id)
            bubble = res[1] if res else None
        except Exception:
            bubble = None
    if bubble is None:
        return list(ids)
    return [i for i in ids if str(i) != str(bubble)]


GOAL_HELD_PREFIX = "goal_held:"


def _held_key(session_id: Any) -> str:
    return f"{GOAL_HELD_PREFIX}{session_id}" if session_id else ""


def save_held_final(session_id: Any, text: Any, chat_id: Any = None) -> bool:
    """Keep the answer a goal turn withheld, so the achieved notice can post it."""
    if not session_id or not text:
        return False
    db = _session_db()
    if db is None:
        return False
    try:
        payload = {"chat_id": (str(chat_id) if chat_id not in (None, "") else None),
                   "text": str(text)}
        db.set_meta(_held_key(session_id), json.dumps(payload))
        return True
    except Exception:
        return False


def load_held_final(session_id: Any) -> Any:
    if not session_id:
        return None
    db = _session_db()
    if db is None:
        return None
    try:
        raw = db.get_meta(_held_key(session_id))
    except Exception:
        return None
    if not raw:
        return None
    # Legacy rows stored the bare withheld text. Treat their chat as unknown so
    # they are still released (never stranded by this change).
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            return raw
        if isinstance(data, dict) and "text" in data:
            return data
    try:
        return json.loads(raw) if isinstance(raw, str) else raw
    except Exception:
        return str(raw) if raw else None


def clear_held_final(session_id: Any) -> None:
    if not session_id:
        return
    db = _session_db()
    if db is None:
        return
    try:
        db.set_meta(_held_key(session_id), "")
    except Exception:
        pass


def _one_line(text: Any, limit: int) -> str:
    """Collapse whitespace/control/Cf runes to one space, trim, cap at limit code points."""
    buf: list[str] = []
    space = False
    for ch in str(text or ""):
        cat = unicodedata.category(ch)
        if ch.isspace() or cat == "Cc" or cat == "Cf":
            space = True
            continue
        if space and buf:
            buf.append(" ")
        space = False
        buf.append(ch)
    out = "".join(buf).strip()
    codepoints = list(out)
    if limit and len(codepoints) > limit:
        out = "".join(codepoints[: limit - 1]) + "…"
    return out


def plan_turn(*, goal_active: bool, suppressible: bool, has_bar: bool, response: Any) -> dict:
    if not goal_active or not suppressible:
        return {"hold": False, "birth": False, "line": ""}
    line = HELD_LINE_PREFIX + _one_line(response, HELD_LINE_LIMIT)
    return {"hold": True, "birth": not has_bar, "line": line}


def plan_notice(*, has_bar: bool, notice: Any) -> dict:
    line = _one_line(notice, NOTICE_LIMIT)
    if not line:
        return {"birth": False, "line": ""}
    return {"birth": not has_bar, "line": line}


__all__ = [
    "goal_bubble_key",
    "load_goal_bubble",
    "goal_bubble_message_id",
    "save_goal_bubble",
    "remember_goal_bubble",
    "clear_goal_bubble",
    "adopt_goal_bubble",
    "filter_goal_bubble_ids",
    "goal_active",
    "goal_running",
    "_one_line",
    "plan_turn",
    "plan_notice",
    "HELD_LINE_PREFIX",
    "HELD_LINE_LIMIT",
    "NOTICE_LIMIT",
]
