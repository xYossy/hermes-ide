import json
from unittest.mock import patch

from hermes_cli import models_pricing


def test_fetch_catalog_pricing_parses(monkeypatch):
    payload = {"data": [{"id": "m1", "pricing": {"prompt": "0.0000005", "completion": "0.000002"}, "context_length": 1000}]}
    monkeypatch.setattr(models_pricing, "_resolve_catalog_provider_config", lambda p: ("https://example.com/v1", "key"))
    monkeypatch.setattr(models_pricing, "_get_json", lambda url, headers, timeout, opener=None: payload)
    res = models_pricing._fetch_catalog_pricing("nous")
    assert res == {"m1": {"prompt": "5e-07", "completion": "2e-06", "context": "1000"}}


def test_fetch_catalog_pricing_no_pricing(monkeypatch):
    payload = {"data": [{"id": "m1", "context_length": 1000}]}
    monkeypatch.setattr(models_pricing, "_resolve_catalog_provider_config", lambda p: ("https://example.com/v1", "key"))
    monkeypatch.setattr(models_pricing, "_get_json", lambda url, headers, timeout, opener=None: payload)
    res = models_pricing._fetch_catalog_pricing("nous", force_refresh=True)
    assert res == {}


def test_fetch_catalog_pricing_no_key(monkeypatch):
    monkeypatch.setattr(models_pricing, "_resolve_catalog_provider_config", lambda p: ("", ""))
    res = models_pricing._fetch_catalog_pricing("nous")
    assert res == {}