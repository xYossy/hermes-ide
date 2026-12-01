from hermes_cli.model_sort import picker_entries
from hermes_cli.modelcmd import model_option_note


def test_nous_priced_with_context(monkeypatch):
    md = {}
    monkeypatch.setattr("agent.models_dev.fetch_models_dev", lambda allow_network=False: md)
    pricing = {"nous-model": {"prompt": "0.0000005", "completion": "0.000002", "context": "200000"}}
    monkeypatch.setattr("hermes_cli.models_pricing.get_pricing_for_provider", lambda p, cached_only=True: pricing)
    rows = picker_entries("nous", ["nous-model"])
    assert rows[0]["price"] >= 0
    assert rows[0]["context"] == 200000
    assert "price unknown" not in model_option_note(rows[0])


def test_models_dev_miss_pricing_hit(monkeypatch):
    monkeypatch.setattr("agent.models_dev.fetch_models_dev", lambda allow_network=False: {})
    pricing = {"m": {"prompt": "0.000001", "completion": "0.000001", "context": "1000"}}
    monkeypatch.setattr("hermes_cli.models_pricing.get_pricing_for_provider", lambda p, cached_only=True: pricing)
    rows = picker_entries("nous", ["m"])
    assert rows[0]["price"] == 2.0
    assert rows[0]["context"] == 1000


def test_both_miss_unknown(monkeypatch):
    monkeypatch.setattr("agent.models_dev.fetch_models_dev", lambda allow_network=False: {})
    monkeypatch.setattr("hermes_cli.models_pricing.get_pricing_for_provider", lambda p, cached_only=True: {})
    rows = picker_entries("nous", ["m"])
    assert rows[0]["price"] == -1.0
    assert model_option_note(rows[0]) == "price unknown"


def test_models_dev_context_wins(monkeypatch):
    md = {"nous": {"models": {"m": {"cost": {"input": 1e-6, "output": 1e-6}, "limit": {"context": 50000}}}}}
    monkeypatch.setattr("agent.models_dev.fetch_models_dev", lambda allow_network=False: md)
    monkeypatch.setattr("agent.models_dev.PROVIDER_TO_MODELS_DEV", {"nous": "nous"})
    pricing = {"m": {"prompt": "0.000001", "completion": "0.000001", "context": "999999"}}
    monkeypatch.setattr("hermes_cli.models_pricing.get_pricing_for_provider", lambda p, cached_only=True: pricing)
    rows = picker_entries("nous", ["m"])
    assert rows[0]["context"] == 50000