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
    pricing_map = None
    try:
        from hermes_cli import models_pricing
        pricing_map = models_pricing.get_pricing_for_provider(provider, cached_only=True)
    except Exception:
        pass
    out: List[Dict[str, Any]] = []
    for mid in model_ids or []:
        entry: Dict[str, Any] = {"id": mid, "price": -1.0, "in": 0.0, "out": 0.0, "context": 0}
        md_provider = mapping.get(provider, provider) if isinstance(mapping, dict) else provider
        prov_data = registry.get(md_provider) if isinstance(registry, dict) else None
        models = prov_data.get("models") if isinstance(prov_data, dict) else None
        md_entry = _lookup(models, mid) if isinstance(models, dict) else None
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
        out.append(entry)
    return out