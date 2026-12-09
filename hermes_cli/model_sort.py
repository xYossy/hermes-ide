"""Local-only sort-key data layer for the Discord /model picker.

Facts (price, context) come only from local caches (models.dev + pricing cache);
every lookup degrades to an unknown entry. No network calls.
"""
from __future__ import annotations

from typing import Any, Dict, List


def _lookup(mapping_container, mid):
    """Shared lookup: exact key first, then a case-insensitive scan. Returns
    the value only when it is a dict, else None. Used for both the models.dev
    entry and the pricing-cache entry."""
    if not isinstance(mapping_container, dict):
        return None
    entry = mapping_container.get(mid)
    if entry is None:
        for k, v in mapping_container.items():
            if str(k).lower() == str(mid).lower():
                entry = v
                break
    return entry if isinstance(entry, dict) else None


def _is_embedding_or_rerank(mid: str) -> bool:
    low = str(mid or "").lower()
    return "embedding" in low or "rerank" in low


def _provider_base_url(provider: str) -> str:
    try:
        from hermes_cli import models_pricing

        base_url, _ = models_pricing._resolve_catalog_provider_config(provider)
        if base_url:
            return base_url
    except Exception:
        pass
    try:
        from hermes_cli import providers

        pdef = providers.get_provider(provider, allow_network=False)
        if pdef is not None and getattr(pdef, "base_url", None):
            return pdef.base_url
    except Exception:
        pass
    return ""


def _resolve_models_dev_provider(registry, provider, mapping):
    if isinstance(mapping, dict):
        md = mapping.get(provider)
        if md is not None:
            return md
    try:
        from utils import base_url_hostname
    except Exception:
        base_url_hostname = None
    host = base_url_hostname(_provider_base_url(provider)) if base_url_hostname else ""
    first_party = set(mapping.values()) if isinstance(mapping, dict) else set()
    if host and isinstance(registry, dict):
        matches = [
            pid for pid, pdata in registry.items()
            if isinstance(pdata, dict) and base_url_hostname(pdata.get("api", "") or "") == host
        ]
        if matches:
            matches.sort(key=lambda p: (0 if p in first_party else 1, p))
            return matches[0]
    return None


def _cross_provider_entry(registry, mapping, mid):
    if not isinstance(registry, dict):
        return None
    first_party = set(mapping.values()) if isinstance(mapping, dict) else set()
    ordered = sorted(p for p in registry if p in first_party) + sorted(p for p in registry if p not in first_party)
    for pid in ordered:
        pdata = registry.get(pid)
        if not isinstance(pdata, dict):
            continue
        models = pdata.get("models")
        if not isinstance(models, dict):
            continue
        entry = _lookup(models, mid)
        if entry is not None and isinstance(entry.get("cost"), dict):
            return entry
    return None


def _moa_aggregator(preset: str):
    try:
        from hermes_cli.config import load_config_readonly, cfg_get

        cfg = load_config_readonly()
        agg = cfg_get(cfg, "moa", "presets", preset, "aggregator", default=None)
        if isinstance(agg, dict):
            return str(agg.get("provider") or "").strip(), str(agg.get("model") or "").strip()
    except Exception:
        pass
    return "", ""


def _build_row(provider: str, mid: str, registry, mapping):
    entry: Dict[str, Any] = {"id": mid, "price": -1.0, "in": 0.0, "out": 0.0, "context": 0}
    md_provider = _resolve_models_dev_provider(registry, provider, mapping)
    if md_provider is None and isinstance(mapping, dict):
        md_provider = mapping.get(provider, provider)
    if md_provider is None:
        md_provider = provider
    prov_data = registry.get(md_provider) if isinstance(registry, dict) else None
    models = prov_data.get("models") if isinstance(prov_data, dict) else None
    md_entry = _lookup(models, mid) if isinstance(models, dict) else None
    if md_entry is None:
        md_entry = _cross_provider_entry(registry, mapping, mid)
    if md_entry is not None:
        cost = md_entry.get("cost")
        if isinstance(cost, dict):
            def _f(v):
                try:
                    return float(v)
                except (TypeError, ValueError):
                    return 0.0
            inp, outp = _f(cost.get("input", 0)), _f(cost.get("output", 0))
            lim = md_entry.get("limit")
            ctx = 0
            if isinstance(lim, dict):
                try:
                    ctx = int(lim.get("context", 0) or 0)
                except (TypeError, ValueError):
                    ctx = 0
            entry.update({"in": inp, "out": outp, "price": inp + outp, "context": ctx})
        else:
            lim = md_entry.get("limit")
            ctx = 0
            if isinstance(lim, dict):
                try:
                    ctx = int(lim.get("context", 0) or 0)
                except (TypeError, ValueError):
                    ctx = 0
            if ctx > 0:
                entry["context"] = ctx
    pricing_map = None
    try:
        from hermes_cli import models_pricing

        pricing_map = models_pricing.get_pricing_for_provider(provider, cached_only=True)
    except Exception:
        pass
    pentry = _lookup(pricing_map, mid)
    if pentry is not None:
        if entry["price"] < 0:
            try:
                if pentry.get("prompt") is not None:
                    entry["in"] = float(pentry["prompt"]) * 1_000_000
                if pentry.get("completion") is not None:
                    entry["out"] = float(pentry["completion"]) * 1_000_000
                entry["price"] = entry["in"] + entry["out"]
            except (TypeError, ValueError):
                pass
        if entry["context"] <= 0:
            try:
                if pentry.get("context") is not None:
                    entry["context"] = int(float(pentry["context"]))
            except (TypeError, ValueError):
                pass
    return entry


def selectable_model_ids(provider: str, model_ids) -> List[Any]:
    """Cheap filter: return the model ids that survive the embedding/rerank
    filter, with no pricing/models.dev/I/O. Single source of the filter rule."""
    out: List[Any] = []
    for mid in (model_ids or []):
        if _is_embedding_or_rerank(mid):
            continue
        out.append(mid)
    return out


def picker_entries(provider: str, model_ids: List[str]) -> List[Dict[str, Any]]:
    """Return one dict per model: {id, price, in, out, context}."""
    registry = {}
    mapping = None
    try:
        from agent import models_dev
        registry = models_dev.fetch_models_dev(allow_network=False) or {}
        mapping = getattr(models_dev, "PROVIDER_TO_MODELS_DEV", None)
    except Exception:
        pass
    out: List[Dict[str, Any]] = []
    for mid in selectable_model_ids(provider, model_ids):
        if str(provider).strip().lower() == "moa":
            agg_provider, agg_model = _moa_aggregator(mid)
            if agg_provider and agg_model:
                row = _build_row(agg_provider, agg_model, registry, mapping)
                row["id"] = mid
                out.append(row)
                continue
        out.append(_build_row(provider, mid, registry, mapping))
    return out
