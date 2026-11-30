import json

import numpy as np
import pandas as pd
import pytest

from intelligence.regime import MarketRegime, RegimeConfig, classify_regime


def candles_from_close(close, spread=1.0):
    close = np.asarray(close, dtype=float)
    return pd.DataFrame({"High": close + spread, "Low": close - spread, "Close": close})


def test_config_rejects_invalid_ema_order():
    with pytest.raises(ValueError, match="fast_ema"):
        RegimeConfig(fast_ema=50, slow_ema=20)


def test_config_rejects_unknown_keys():
    with pytest.raises(ValueError, match="unknown"):
        RegimeConfig.from_mapping({"trend_adxx": 25})


def test_config_loads_from_json(tmp_path):
    path = tmp_path / "regime.json"
    path.write_text(json.dumps({"fast_ema": 10, "slow_ema": 30}), encoding="utf-8")
    config = RegimeConfig.from_json(path)
    assert config.fast_ema == 10
    assert config.slow_ema == 30


def test_custom_ohlc_column_names_are_supported():
    frame = candles_from_close(np.linspace(100, 180, 180), spread=0.5)
    frame = frame.rename(columns={"High": "high", "Low": "low", "Close": "close"})
    config = RegimeConfig(high_column="high", low_column="low", close_column="close")
    assert classify_regime(frame, config).regime == MarketRegime.TRENDING_UP


def test_requires_complete_ohlc_history():
    with pytest.raises(ValueError, match="at least"):
        classify_regime(candles_from_close(np.linspace(100, 110, 30)))


def test_missing_ohlc_column_is_rejected():
    with pytest.raises(ValueError, match="missing OHLC"):
        classify_regime(pd.DataFrame({"Close": [100.0] * 100}))


def test_strong_rising_market_is_trending_up():
    result = classify_regime(candles_from_close(np.linspace(100, 180, 180), 0.5))
    assert result.regime == MarketRegime.TRENDING_UP
    assert result.trend_direction == "UP"
    assert result.adx >= 22


def test_strong_falling_market_is_trending_down():
    result = classify_regime(candles_from_close(np.linspace(180, 100, 180), 0.5))
    assert result.regime == MarketRegime.TRENDING_DOWN
    assert result.trend_direction == "DOWN"


def test_flat_market_is_ranging():
    result = classify_regime(candles_from_close(np.full(180, 100.0), 0.5))
    assert result.regime == MarketRegime.RANGING


def test_volatility_expansion_overrides_trend_classification():
    frame = candles_from_close(np.linspace(100, 130, 180), 0.5)
    frame.loc[frame.index[-1], "High"] += 40
    result = classify_regime(frame)
    assert result.regime == MarketRegime.HIGH_VOLATILITY
    assert result.volatility_ratio >= 1.8


def test_invalid_high_low_relationship_is_rejected():
    frame = candles_from_close(np.linspace(100, 110, 100))
    frame.loc[frame.index[-1], "High"] = frame.loc[frame.index[-1], "Low"] - 1
    with pytest.raises(ValueError, match="High below Low"):
        classify_regime(frame)
