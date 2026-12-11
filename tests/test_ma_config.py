import json

import pandas as pd
import pytest

from signal_filter import SMAFilterConfig, calculate_moving_average, calculate_sma_trend


def test_market_state_ma_json_schema_loads(tmp_path):
    path = tmp_path / "ma.json"
    path.write_text(json.dumps({
        "moving_average": {
            "enabled": True,
            "timeframes": {"5m": True, "15m": False, "1h": True},
            "fast_period": 2,
            "slow_period": 4,
            "fast_type": "EMA",
            "slow_type": "SMA",
            "close_column": "Close",
            "ema_rma_warmup_multiplier": 3,
        }
    }))
    config = SMAFilterConfig.from_json(path)
    assert config.enabled
    assert config.fast_type == "EMA"
    assert config.slow_type == "SMA"
    assert config.ema_rma_warmup_multiplier == 3
    assert config.for_timeframe("5m").enabled
    assert not config.for_timeframe("15m").enabled
    assert config.for_timeframe("4h").enabled


def test_global_switch_disables_every_timeframe():
    config = SMAFilterConfig(enabled=False, timeframes={"5m": True, "1h": True})
    assert not config.for_timeframe("5m").enabled
    assert not config.for_timeframe("1h").enabled


def test_timeframe_switch_does_not_change_other_timeframes():
    config = SMAFilterConfig(timeframes={"5m": False, "1h": True})
    assert not config.for_timeframe("5m").enabled
    assert config.for_timeframe("1h").enabled
    assert config.for_timeframe("4h").enabled


def test_ema_rma_warmup_multiplier_requires_configured_history():
    values = pd.Series(range(1, 13), dtype="float64")
    assert calculate_moving_average(values.iloc[:5], 2, "EMA", 3) is None
    assert calculate_moving_average(values.iloc[:5], 2, "RMA", 3) is None
    assert calculate_moving_average(values, 2, "EMA", 3) is not None
    assert calculate_moving_average(values, 2, "RMA", 3) is not None


def test_warmup_multiplier_does_not_extend_sma_or_wma_history():
    values = pd.Series([1.0, 2.0, 3.0, 4.0])
    assert calculate_moving_average(values, 2, "SMA", 3) == pytest.approx(3.5)
    assert calculate_moving_average(values, 2, "WMA", 3) == pytest.approx(11 / 3)


def test_minimum_history_uses_the_longest_configured_average():
    config = SMAFilterConfig(
        fast_period=10, slow_period=20,
        fast_type="EMA", slow_type="SMA",
        ema_rma_warmup_multiplier=3,
    )
    assert config.minimum_history == 30


def test_insufficient_ema_warmup_bypasses_trend_filter():
    config = SMAFilterConfig(
        fast_period=2, slow_period=4,
        fast_type="EMA", slow_type="SMA",
        ema_rma_warmup_multiplier=3,
    )
    candles = pd.DataFrame({"Close": range(1, 10)})
    assert calculate_sma_trend(candles, config) is None


@pytest.mark.parametrize("timeframe", ["2m", "1w", ""])
def test_unknown_timeframe_is_rejected(timeframe):
    with pytest.raises(ValueError, match="unsupported moving-average timeframe"):
        SMAFilterConfig().for_timeframe(timeframe)


def test_invalid_timeframe_switch_is_rejected():
    with pytest.raises(ValueError, match="true or false"):
        SMAFilterConfig(timeframes={"5m": "yes"})


def test_nonpositive_warmup_multiplier_is_rejected():
    with pytest.raises(ValueError, match="positive integer"):
        SMAFilterConfig(ema_rma_warmup_multiplier=0)
