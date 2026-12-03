import json

import pandas as pd
import pytest

from alerts import Alert, BUY, SELL
from signal_filter import (
    SMAFilterConfig,
    calculate_moving_average,
    calculate_sma_trend,
    filter_alerts_by_sma,
)


def _alerts():
    return [
        Alert("X", BUY, 9.0, 10.0, 1.0, 1.0, 1.0),
        Alert("X", SELL, 11.0, 10.0, 1.0, 1.0, 1.0),
    ]


def test_default_filter_requires_fast_average_above_slow_for_buy():
    cfg = SMAFilterConfig(fast_period=2, slow_period=4)
    trend = calculate_sma_trend(pd.DataFrame({"Close": [1, 2, 3, 4, 5]}), cfg)
    assert trend.direction == "BULLISH"
    assert [a.signal for a in filter_alerts_by_sma(_alerts(), trend, cfg)] == [BUY]


def test_sell_requires_fast_average_below_slow_average():
    cfg = SMAFilterConfig(fast_period=2, slow_period=4)
    trend = calculate_sma_trend(pd.DataFrame({"Close": [5, 4, 3, 2, 1]}), cfg)
    assert trend.direction == "BEARISH"
    assert [a.signal for a in filter_alerts_by_sma(_alerts(), trend, cfg)] == [SELL]


def test_equal_averages_block_both_directions():
    cfg = SMAFilterConfig(fast_period=2, slow_period=4)
    trend = calculate_sma_trend(pd.DataFrame({"Close": [10, 10, 10, 10]}), cfg)
    assert trend.direction == "NEUTRAL"
    assert filter_alerts_by_sma(_alerts(), trend, cfg) == []


def test_insufficient_history_bypasses_filter_and_preserves_signals():
    cfg = SMAFilterConfig(fast_period=2, slow_period=4)
    alerts = _alerts()
    assert calculate_sma_trend(pd.DataFrame({"Close": [1, 2, 3]}), cfg) is None
    assert filter_alerts_by_sma(alerts, None, cfg) is alerts


def test_missing_close_column_bypasses_filter_and_preserves_signals():
    cfg = SMAFilterConfig(fast_period=2, slow_period=4)
    alerts = _alerts()
    trend = calculate_sma_trend(pd.DataFrame({"Adj Close": [1, 2, 3, 4]}), cfg)
    assert trend is None
    assert filter_alerts_by_sma(alerts, trend, cfg) is alerts


def test_disabled_filter_preserves_all_alerts():
    cfg = SMAFilterConfig(enabled=False)
    alerts = _alerts()
    assert filter_alerts_by_sma(alerts, None, cfg) is alerts


@pytest.mark.parametrize(
    ("kind", "expected"),
    [
        ("SMA", 3.0),
        ("EMA", 3.5185185185185186),
        ("WMA", 11 / 3),
        ("RMA", 3.125),
    ],
)
def test_supported_moving_average_calculations(kind, expected):
    result = calculate_moving_average(pd.Series([1.0, 2.0, 3.0, 4.0]), 2, kind)
    assert result == pytest.approx(expected)


def test_fast_and_slow_types_can_be_configured_independently():
    cfg = SMAFilterConfig(
        fast_period=2, slow_period=4, fast_type="ema", slow_type="wma"
    )
    assert cfg.fast_type == "EMA"
    assert cfg.slow_type == "WMA"
    trend = calculate_sma_trend(pd.DataFrame({"Close": [1, 2, 3, 4, 5]}), cfg)
    assert trend is not None


def test_config_loads_new_section_and_preserves_old_section(tmp_path):
    for section_name in ("ma_trend_filter", "sma_trend_filter"):
        path = tmp_path / "signal.json"
        path.write_text(json.dumps({
            section_name: {
                "enabled": True, "fast_period": 5, "slow_period": 20,
                "fast_type": "EMA", "slow_type": "RMA",
            }
        }))
        cfg = SMAFilterConfig.from_json(path)
        assert cfg.fast_type == "EMA"
        assert cfg.slow_type == "RMA"


@pytest.mark.parametrize("kind", ["DEMA", "", "unknown"])
def test_unsupported_average_type_is_rejected(kind):
    with pytest.raises(ValueError, match="fast_type"):
        SMAFilterConfig(fast_type=kind)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"fast_period": 0, "slow_period": 200},
        {"fast_period": 200, "slow_period": 50},
        {"fast_period": 50, "slow_period": 1},
    ],
)
def test_invalid_periods_are_rejected(kwargs):
    with pytest.raises(ValueError):
        SMAFilterConfig(**kwargs)
