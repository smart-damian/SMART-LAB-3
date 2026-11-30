import pandas as pd
import pytest

import intelligence.integration as integration


class FakeRegime:
    regime = type("Regime", (), {"value": "RANGING"})()
    reason = "range detected"


class FakeStructure:
    direction = "NEUTRAL"
    reason = "no structure break"


class FakeLiquidity:
    reason = "no liquidity pools"
    structure = FakeStructure()


def test_runs_regime_and_liquidity_and_reuses_structure(monkeypatch):
    calls = []
    monkeypatch.setattr(
        integration, "classify_regime",
        lambda candles, config: calls.append("regime") or FakeRegime(),
    )
    monkeypatch.setattr(
        integration, "analyze_liquidity",
        lambda candles, config: calls.append("liquidity") or FakeLiquidity(),
    )
    monkeypatch.setattr(
        integration, "confirm_market_move",
        lambda *args, **kwargs: pytest.fail("confirmation must be skipped"),
    )

    result = integration.analyze_market_intelligence(pd.DataFrame({"x": [1]}))

    assert calls == ["regime", "liquidity"]
    assert result.structure is result.liquidity.structure
    assert result.confirmation is None
    assert result.requested_direction is None
    assert "not evaluated" in result.observations[-1]


def test_runs_confirmation_only_for_explicit_direction(monkeypatch):
    expected = object()
    seen = {}

    monkeypatch.setattr(integration, "classify_regime", lambda *args: FakeRegime())
    monkeypatch.setattr(integration, "analyze_liquidity", lambda *args: FakeLiquidity())

    def fake_confirmation(candles, direction, config, timeframe_directions):
        seen.update(direction=direction, timeframe_directions=timeframe_directions)
        return expected

    monkeypatch.setattr(integration, "confirm_market_move", fake_confirmation)
    result = integration.analyze_market_intelligence(
        pd.DataFrame({"x": [1]}),
        direction="BULLISH",
        timeframe_directions={"4h": "BULLISH"},
    )

    assert result.confirmation is expected
    assert result.requested_direction == "BULLISH"
    assert seen == {
        "direction": "BULLISH",
        "timeframe_directions": {"4h": "BULLISH"},
    }


def test_rejects_invalid_direction_before_running_engines(monkeypatch):
    monkeypatch.setattr(
        integration, "classify_regime",
        lambda *args: pytest.fail("engines must not run"),
    )
    with pytest.raises(ValueError, match="BULLISH, BEARISH, or None"):
        integration.analyze_market_intelligence(pd.DataFrame(), direction="LONG")


def test_timeframe_directions_require_explicit_direction(monkeypatch):
    monkeypatch.setattr(integration, "classify_regime", lambda *args: FakeRegime())
    monkeypatch.setattr(integration, "analyze_liquidity", lambda *args: FakeLiquidity())
    with pytest.raises(ValueError, match="requires an explicit direction"):
        integration.analyze_market_intelligence(
            pd.DataFrame({"x": [1]}),
            timeframe_directions={"4h": "BULLISH"},
        )


def test_rejects_wrong_config_type():
    with pytest.raises(ValueError, match="IntelligenceConfig"):
        integration.analyze_market_intelligence(
            pd.DataFrame({"x": [1]}), config={}
        )
