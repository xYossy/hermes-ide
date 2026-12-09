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


def test_alias_slug_resolved_by_endpoint(monkeypatch):
    md = {"zai": {"api": "https://api.z.ai/api/paas/v4", "models": {"glm-4.7-flash": {"cost": {"input": 0, "output": 0}, "limit": {"context": 200000}}}}}
    monkeypatch.setattr("agent.models_dev.fetch_models_dev", lambda allow_network=False: md)
    monkeypatch.setattr("agent.models_dev.PROVIDER_TO_MODELS_DEV", {})
    monkeypatch.setattr("hermes_cli.models_pricing.get_pricing_for_provider", lambda p, cached_only=True: {})
    monkeypatch.setattr("hermes_cli.models_pricing._resolve_catalog_provider_config", lambda p: ("https://api.z.ai/api/paas/v4", ""))
    rows = picker_entries("zai-free", ["glm-4.7-flash"])
    assert rows and rows[0]["context"] == 200000


def test_cross_provider_fallback_first_party(monkeypatch):
    md = {
        "reseller": {"api": "https://reseller.example", "models": {"kimi-k2.6": {"cost": {"input": 1, "output": 2}, "limit": {"context": 100}}}},
        "kimi-for-coding": {"api": "https://kimi.example", "models": {"kimi-k2.6": {"cost": {"input": 3, "output": 4}, "limit": {"context": 200}}}},
    }
    monkeypatch.setattr("agent.models_dev.fetch_models_dev", lambda allow_network=False: md)
    monkeypatch.setattr("agent.models_dev.PROVIDER_TO_MODELS_DEV", {"kimi": "kimi-for-coding"})
    monkeypatch.setattr("hermes_cli.models_pricing.get_pricing_for_provider", lambda p, cached_only=True: {})
    monkeypatch.setattr("hermes_cli.models_pricing._resolve_catalog_provider_config", lambda p: ("", ""))
    rows = picker_entries("opencode-go", ["kimi-k2.6"])
    assert rows and rows[0]["in"] == 3 and rows[0]["context"] == 200


def test_embedding_excluded(monkeypatch):
    monkeypatch.setattr("agent.models_dev.fetch_models_dev", lambda allow_network=False: {})
    monkeypatch.setattr("agent.models_dev.PROVIDER_TO_MODELS_DEV", {})
    monkeypatch.setattr("hermes_cli.models_pricing.get_pricing_for_provider", lambda p, cached_only=True: {})
    rows = picker_entries("opencode-go", ["text-embedding-3-small", "chat-model"])
    assert [r["id"] for r in rows] == ["chat-model"]


def test_moa_preset_resolves_aggregator(monkeypatch):
    md = {"openrouter": {"api": "https://openrouter.ai/api", "models": {"anthropic/claude-opus-4.8": {"cost": {"input": 5, "output": 6}, "limit": {"context": 300}}}}}
    monkeypatch.setattr("agent.models_dev.fetch_models_dev", lambda allow_network=False: md)
    monkeypatch.setattr("agent.models_dev.PROVIDER_TO_MODELS_DEV", {"openrouter": "openrouter"})
    monkeypatch.setattr("hermes_cli.models_pricing.get_pricing_for_provider", lambda p, cached_only=True: {})
    # simpler: patch _moa_aggregator

    import hermes_cli.model_sort as ms
    monkeypatch.setattr(ms, "_moa_aggregator", lambda preset: ("openrouter", "anthropic/claude-opus-4.8"))
    rows = picker_entries("moa", ["default"])
    assert rows and rows[0]["id"] == "default" and rows[0]["context"] == 300