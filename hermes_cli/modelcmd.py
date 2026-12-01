"""Python twin of ``internal/modelcmd`` (Go canonical): the rendering/trimming
halves of ``/model`` — the no-arg listing text, the picker's provider rows,
and the post-switch confirmation block. Repo deployments (pip, docker) carry
no Go toolchain, so the runtime imports this twin (same arrangement as
``internal/servingidentity``); ``tests/hermes_cli/test_modelcmd_contract.py``
pipes the shared table (``testdata/cases.json``) through the running Go
binary and asserts identical answers. Parsing is NOT re-implemented here — it
lives in ``hermes_cli.model_switch.parse_model_switch_args``."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

DEFAULT_MAX_PICKER_PROVIDERS = 25  # Discord select-menu option cap
DEFAULT_MAX_PICKER_MODELS = 50

_EN_LABELS = {
    "current_label": "Current: `{model}` on {provider}",
    "current_tag": " (current)",
    "more_models_suffix": " (+{count} more)",
    "usage_switch_model": "`/model <name>` — switch model",
    "usage_switch_provider": "`/model <name> --provider <slug>` — switch provider",
    "usage_persist": "`/model <name> --global` — persist",
}

# Confirmation wire key -> i18n key where the catalog name differs from the wire name.
_CONFIRM_I18N_KEYS = {
    "switched": "switched", "provider": "provider_label", "context": "context_label",
    "warning": "warning_prefix", "saved_global": "saved_global",
    "session_only": "session_only_hint",
}


def listing_record(
    current_model: str,
    current_provider_label: str,
    providers: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Assemble the wire record RenderListing consumes: labels pre-localized
    here (the Go side renders only); provider rows pass through verbatim."""
    from agent.i18n import t

    return {
        "current_model": current_model or "unknown",
        "current_provider_label": current_provider_label or "unknown",
        "labels": {key: t(f"gateway.model.{key}") for key in _EN_LABELS},
        "providers": providers,
    }


def _label(labels: Dict[str, str], key: str) -> str:
    v = (labels or {}).get(key)
    return v if v else _EN_LABELS[key]


def _format(template: str, **vars: str) -> str:
    try:
        return template.format(**vars)
    except (KeyError, IndexError):
        return template


def render_model_listing(record: Dict[str, Any]) -> str:
    """Lay out the no-arg ``/model`` reply: current line, one block per
    provider, then the three usage lines. Mirrors Go RenderListing."""
    labels = record.get("labels") or {}
    lines = [
        _format(
            _label(labels, "current_label"),
            model=record.get("current_model") or "unknown",
            provider=record.get("current_provider_label") or "unknown",
        ),
        "",
    ]
    for p in record.get("providers") or []:
        tag = _label(labels, "current_tag") if p.get("is_current") else ""
        lines.append(f"**{p['name']}** `--provider {p['slug']}`{tag}:")
        models = p.get("models") or []
        if models:
            model_strs = ", ".join(f"`{m}`" for m in models)
            hidden = int(p.get("total_models") or 0) - len(models)
            extra = (
                _format(_label(labels, "more_models_suffix"), count=str(hidden))
                if hidden > 0
                else ""
            )
            lines.append(f"  {model_strs}{extra}")
        elif p.get("api_url"):
            lines.append(f"  `{p['api_url']}`")
        lines.append("")
    lines.extend(
        [
            _label(labels, "usage_switch_model"),
            _label(labels, "usage_switch_provider"),
            _label(labels, "usage_persist"),
        ]
    )
    return "\n".join(lines)


def build_picker_rows(
    providers: List[Dict[str, Any]],
    current_provider: str = "",
    max_providers: int = DEFAULT_MAX_PICKER_PROVIDERS,
    max_models: int = DEFAULT_MAX_PICKER_MODELS,
) -> List[Dict[str, Any]]:
    """Trim raw provider rows to what the interactive picker can render.
    Mirrors Go PickerOptions: drop rows without models AND without an
    ``api_url``; cap the model lists (``total_models`` keeps the full count
    so "+N more" stays truthful); mark ``is_current`` exactly on the row
    matching *current_provider*; cap the row count, always keeping the
    current provider."""
    max_providers = max_providers or DEFAULT_MAX_PICKER_PROVIDERS
    max_models = max_models or DEFAULT_MAX_PICKER_MODELS
    current = (current_provider or "").strip().lower()
    rows: List[Dict[str, Any]] = []
    for p in providers or []:
        models = [m for m in (p.get("models") or []) if isinstance(m, str)]
        if not models and not str(p.get("api_url") or "").strip():
            continue
        p = dict(p)
        if len(models) > max_models:
            p["models"] = models[:max_models]
        p["is_current"] = str(p.get("slug") or "").lower() == current
        rows.append(p)
    if len(rows) > max_providers:
        current_idx = next(
            (i for i, r in enumerate(rows) if r.get("is_current")), -1
        )
        keep = rows[:max_providers]
        if current_idx >= max_providers:
            keep[-1], rows[current_idx] = rows[current_idx], keep[-1]
        rows = keep
    return rows


_CONFIRM_LABELS = {
    "switched": "Model switched to `{model}`",
    "provider": "Provider: {provider}",
    "context": "Context: {tokens} tokens",
    "warning": "Warning: {warning}",
    "saved_global": "Saved to config.yaml (`--global`)",
    "session_only": "_(session only — add `--global` to persist)_",
    "once": "(next turn only — restores after one response)",
}

# The CLI's indented flavor of the same confirmation block.
CLI_CONFIRM_LABELS = {
    "switched": "  ✓ Model switched: {model}",
    "provider": "    Provider: {provider}",
    "context": "    Context: {tokens} tokens",
    "warning": "    ⚠ {warning}",
    "saved_global": "    Saved to config.yaml (--global)",
    "session_only": "    (session only — add --global to persist)",
    "once": "    (next turn only — restores after one response)",
}


def confirmation_record(
    model: str,
    provider: str,
    *,
    tokens: int = 0,
    warning: str = "",
    scope: str = "session",
    global_error: str = "",
    labels: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Assemble the wire record RenderConfirmation consumes: labels from
    ``agent.i18n`` unless a preset is passed (the CLI passes
    ``CLI_CONFIRM_LABELS``); "once" has no catalog entry."""
    from agent.i18n import t

    if labels is None:
        labels = {k: t(f"gateway.model.{v}") for k, v in _CONFIRM_I18N_KEYS.items()}
    return {
        "model": model or "unknown",
        "provider": provider or "unknown",
        "tokens": int(tokens or 0),
        "warning": warning or "",
        "scope": scope or "session",
        "global_error": global_error or "",
        "labels": labels,
    }


def render_confirmation(record: Dict[str, Any]) -> str:
    """Lay out the post-switch reply: switched, provider, context tokens,
    warning, then the scope tail. Mirrors Go RenderConfirmation."""
    src = record.get("labels") or {}
    lab = {k: (src.get(k) or v) for k, v in _CONFIRM_LABELS.items()}
    lines = [
        _format(lab["switched"], model=record.get("model") or "unknown"),
        _format(lab["provider"], provider=record.get("provider") or "unknown"),
    ]
    tokens = int(record.get("tokens") or 0)
    if tokens > 0:
        lines.append(_format(lab["context"], tokens=f"{tokens:,}"))
    if record.get("warning"):
        lines.append(_format(lab["warning"], warning=record["warning"]))
    scope, global_error = record.get("scope") or "session", record.get("global_error") or ""
    if scope == "global" and global_error:
        lines.append(_format(lab["warning"], warning=global_error))
        lines.append(lab["session_only"])
    elif scope == "global":
        lines.append(lab["saved_global"])
    elif scope == "once":
        lines.append(lab["once"])
    else:
        lines.append(lab["session_only"])
    return "\n".join(lines)


def entries_from_catalog(payload) -> list[dict]:
    """Mirror ``internal/modelcmd.EntriesFromCatalog``.

    Parse an OpenAI-style ``{"data":[{...}]}`` payload (or a bare array) into
    rows ``{id, in, out, context, priced}``. ``in``/``out`` are USD per million
    tokens (converted from the per-token figures the endpoint returns);
    ``priced`` is False when no parseable pricing block was present, so an
    unknown price is never confused with a free model. A non-JSON payload
    returns ``None`` (Go returns nil, which JSON-decodes to the same null).
    Order is preserved.
    """
    import json as _json

    if isinstance(payload, (bytes, bytearray)):
        text = payload.decode("utf-8", "replace")
    elif isinstance(payload, str):
        text = payload
    else:
        # Already-decoded object: normalize to the same path.
        return _entries_from_catalog_obj(payload)
    try:
        obj = _json.loads(text)
    except (ValueError, TypeError):
        return None
    return _entries_from_catalog_obj(obj)


def _entries_from_catalog_obj(obj) -> list[dict]:
    if isinstance(obj, list):
        items = obj
    elif isinstance(obj, dict):
        data = obj.get("data")
        if not isinstance(data, list):
            return []
        items = data
    else:
        return []
    out: list[dict] = []
    for raw in items:
        if not isinstance(raw, dict):
            continue
        mid = raw.get("id")
        if not isinstance(mid, str) or not mid:
            continue
        entry = {"id": mid, "in": 0.0, "out": 0.0, "context": 0, "priced": False}

        def _f(v):
            if isinstance(v, bool):
                return None
            if isinstance(v, (int, float)):
                return float(v)
            if isinstance(v, str):
                try:
                    return float(v)
                except (TypeError, ValueError):
                    return None
            return None

        def _cost_price(v):
            if isinstance(v, dict):
                return _f(v.get("price"))
            return _f(v)

        in_pm = None
        out_pm = None
        # 1. pricing.prompt / pricing.completion (per token -> per million).
        pricing = raw.get("pricing")
        if isinstance(pricing, dict):
            iv = _f(pricing.get("prompt"))
            ov = _f(pricing.get("completion"))
            if iv is not None:
                in_pm = iv * 1_000_000
            if ov is not None:
                out_pm = ov * 1_000_000
        # 2 & 3. cost.* (already per million).
        cost = raw.get("cost")
        if isinstance(cost, dict):
            text = cost.get("text")
            if isinstance(text, dict):
                iv = _cost_price(text.get("input"))
                if in_pm is None and iv is not None:
                    in_pm = iv
                ov = _cost_price(text.get("output"))
                if out_pm is None and ov is not None:
                    out_pm = ov
            if in_pm is None:
                iv = _cost_price(cost.get("input"))
                if iv is not None:
                    in_pm = iv
            if out_pm is None:
                ov = _cost_price(cost.get("output"))
                if ov is not None:
                    out_pm = ov
        if in_pm is not None or out_pm is not None:
            entry["priced"] = True
        if in_pm is not None:
            entry["in"] = in_pm
        if out_pm is not None:
            entry["out"] = out_pm

        # Context precedence: context_length, then limit.context.
        ctx_parsed = False
        ctx_val = raw.get("context_length")
        if ctx_val is not None:
            if isinstance(ctx_val, bool):
                pass
            elif isinstance(ctx_val, (int, float)):
                entry["context"] = int(ctx_val)
                ctx_parsed = True
            elif isinstance(ctx_val, str):
                try:
                    entry["context"] = int(float(ctx_val))
                    ctx_parsed = True
                except (TypeError, ValueError):
                    pass
        if not ctx_parsed:
            lim = raw.get("limit")
            if isinstance(lim, dict):
                lv = lim.get("context")
                if isinstance(lv, bool):
                    pass
                elif isinstance(lv, (int, float)):
                    entry["context"] = int(lv)
                elif isinstance(lv, str):
                    try:
                        entry["context"] = int(float(lv))
                    except (TypeError, ValueError):
                        pass
        out.append(entry)
    return out


SORT_MODES = ("catalog", "price", "name", "context")
def normalize_sort_mode(mode: str) -> str:
    """Mirror internal/modelcmd NormalizeSortMode."""
    m = (mode or "").strip().lower()
    return m if m in ("price", "name", "context") else "catalog"
def _num(v, default=0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _usd(v) -> str:
    v = _num(v, 0.0)
    if 0 < v < 0.01:
        s = f"{v:.4f}"
        s = s.rstrip("0").rstrip(".")
        return s
    return f"{v:.2f}"
def _id_key(e) -> tuple:
    raw = str((e or {}).get("id", ""))
    return (raw.lower(), raw)
def sort_model_entries(entries, mode, current: str = "") -> list:
    """Mirror internal/modelcmd SortModels exactly. Returns ordered IDs."""
    ordered = list(entries or [])
    mode = normalize_sort_mode(mode)
    if mode == "price":
        ordered.sort(key=lambda e: (_num((e or {}).get("price"), -1.0) < 0,
                                    max(_num((e or {}).get("price"), -1.0), 0.0), _id_key(e)))
    elif mode == "name":
        ordered.sort(key=_id_key)
    elif mode == "context":
        ordered.sort(key=lambda e: (int(_num((e or {}).get("context", 0))) <= 0,
                                    -int(_num((e or {}).get("context", 0))), _id_key(e)))
    ids = [str((e or {}).get("id")) for e in ordered]
    if current:
        c = str(current)
        if c in ids:
            ids = [c] + [i for i in ids if i != c]
    return ids
def model_option_note(entry, current: bool = False) -> str:
    """Mirror internal/modelcmd PickerOptionNote."""
    entry = entry or {}
    price = _num(entry.get("price"), -1.0)
    ctx = int(_num(entry.get("context", 0)))
    inp, out = _num(entry.get("in", 0)), _num(entry.get("out", 0))
    if price == 0:
        head = "free"
    elif price < 0:
        head = "price unknown"
    else:
        head = f"in ${_usd(inp)} · out ${_usd(out)}"
    parts = [head]
    if ctx > 0:
        label = f"{ctx // 1_000_000}M" if ctx >= 1_000_000 else (f"{ctx // 1000}k" if ctx >= 1000 else str(ctx))
        parts.append(f"{label} ctx")
    if current:
        parts.append("current")
    return " · ".join(parts)
