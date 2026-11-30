import pandas as pd
import pytest

from alerts import Alert, BUY, SELL
from signal_filter import (
    SMAFilterConfig,
    calculate_sma_trend,
    filter_alerts_by_sma,
)


def _alerts():
    return [
        Alert("X", BUY, 9.0, 10.0, 1.0, 1.0, 1.0),
        Alert("X", SELL, 11.0, 10.0, 1.0, 1.0, 1.0),
    ]


def test_default_sma_filter_requires_50_over_200_for_buy():
    cfg = SMAFilterConfig(fast_period=2, slow_period=4)
    candles = pd.DataFrame({"Close": [1, 2, 3, 4, 5]})
    trend = calculate_sma_trend(candles, cfg)
    assert trend.direction == "BULLISH"
    assert [a.signal for a in filter_alerts_by_sma(_alerts(), trend, cfg)] == [BUY]


def test_sell_requires_fast_sma_below_slow_sma():
    cfg = SMAFilterConfig(fast_period=2, slow_period=4)
    candles = pd.DataFrame({"Close": [5, 4, 3, 2, 1]})
    trend = calculate_sma_trend(candles, cfg)
    assert trend.direction == "BEARISH"
    assert [a.signal for a in filter_alerts_by_sma(_alerts(), trend, cfg)] == [SELL]


def test_equal_smas_block_both_directions():
    cfg = SMAFilterConfig(fast_period=2, slow_period=4)
    candles = pd.DataFrame({"Close": [10, 10, 10, 10]})
    trend = calculate_sma_trend(candles, cfg)
    assert trend.direction == "NEUTRAL"
    assert filter_alerts_by_sma(_alerts(), trend, cfg) == []


def test_insufficient_history_blocks_signals():
    cfg = SMAFilterConfig(fast_period=2, slow_period=4)
    candles = pd.DataFrame({"Close": [1, 2, 3]})
    assert calculate_sma_trend(candles, cfg) is None
    assert filter_alerts_by_sma(_alerts(), None, cfg) == []


def test_disabled_filter_preserves_all_alerts():
    cfg = SMAFilterConfig(enabled=False)
    alerts = _alerts()
    assert filter_alerts_by_sma(alerts, None, cfg) is alerts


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
