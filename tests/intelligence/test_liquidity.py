import pandas as pd
import pytest

from intelligence.liquidity import LiquidityConfig, analyze_liquidity
from intelligence.structure import StructureConfig


def frame(high, low, close):
    return pd.DataFrame(
        {"High": high, "Low": low, "Close": close},
        index=pd.date_range("2026-01-01", periods=len(close), freq="h"),
    ).astype(float)


def cfg(**overrides):
    values = {
        "structure": StructureConfig(left_bars=1, right_bars=1, min_bars=5),
        "equal_level_tolerance_pct": 0.01,
        "min_touches": 2,
    }
    values.update(overrides)
    return LiquidityConfig(**values)


def equal_highs_frame():
    return frame(
        [10, 15, 12, 14.95, 12, 13, 16],
        [8, 9, 10, 8, 9, 10, 11],
        [9, 12, 11, 12, 11, 12, 15],
    )


def test_groups_confirmed_equal_highs_as_buy_side_pool():
    result = analyze_liquidity(equal_highs_frame(), cfg())
    pool = next(pool for pool in result.pools if pool.side == "BUY_SIDE")
    assert pool.touches == 2
    assert pool.level == pytest.approx(14.975)
    assert pool.swing_indices == (1, 3)


def test_groups_confirmed_equal_lows_as_sell_side_pool():
    candles = frame(
        [12, 13, 14, 13, 12, 13, 14],
        [10, 8, 9, 8.05, 9, 10, 11],
        [11, 9, 11, 9, 10, 11, 13],
    )
    result = analyze_liquidity(candles, cfg())
    pool = next(pool for pool in result.pools if pool.side == "SELL_SIDE")
    assert pool.touches == 2
    assert pool.level == pytest.approx(8.025)


def test_wick_above_equal_highs_and_close_below_is_bearish_sweep():
    candles = equal_highs_frame()
    candles.loc[candles.index[-1], "High"] = 16.0
    candles.loc[candles.index[-1], "Close"] = 14.0
    result = analyze_liquidity(candles, cfg())
    assert result.latest_sweep is not None
    assert result.latest_sweep.side == "BUY_SIDE"
    assert result.latest_sweep.direction == "BEARISH"
    assert result.latest_sweep.index == 6


def test_wick_below_equal_lows_and_close_above_is_bullish_sweep():
    candles = frame(
        [12, 13, 14, 13, 12, 13, 14],
        [10, 8, 9, 8.05, 9, 10, 7],
        [11, 9, 11, 9, 10, 11, 9],
    )
    result = analyze_liquidity(candles, cfg())
    assert result.latest_sweep is not None
    assert result.latest_sweep.side == "SELL_SIDE"
    assert result.latest_sweep.direction == "BULLISH"


def test_wick_through_without_close_back_inside_is_not_sweep():
    candles = equal_highs_frame()
    candles.loc[candles.index[-1], "High"] = 16.0
    candles.loc[candles.index[-1], "Close"] = 15.5
    result = analyze_liquidity(candles, cfg())
    assert not result.sweeps


def test_pool_cannot_be_swept_before_all_touches_are_confirmed():
    candles = equal_highs_frame()
    candles.loc[candles.index[4], "High"] = 16.0
    candles.loc[candles.index[4], "Close"] = 14.0
    result = analyze_liquidity(candles, cfg())
    assert not any(event.index == 4 for event in result.sweeps)


def test_sweep_buffer_requires_deeper_wick():
    candles = equal_highs_frame()
    candles.loc[candles.index[-1], "High"] = 15.0
    candles.loc[candles.index[-1], "Close"] = 14.0
    result = analyze_liquidity(candles, cfg(sweep_buffer_pct=0.01))
    assert not result.sweeps


def test_minimum_touch_count_must_be_at_least_two():
    with pytest.raises(ValueError, match="at least 2"):
        cfg(min_touches=1)


def test_analysis_exposes_structure_context():
    candles = equal_highs_frame()
    candles.loc[candles.index[-1], "High"] = 16.0
    candles.loc[candles.index[-1], "Close"] = 14.0
    result = analyze_liquidity(candles, cfg())
    assert result.structure is not None
    assert result.latest_sweep is not None
