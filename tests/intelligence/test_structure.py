import numpy as np
import pandas as pd
import pytest

from intelligence.structure import (
    StructureConfig,
    analyze_market_structure,
)


def make_candles(high, low, close):
    return pd.DataFrame(
        {"High": high, "Low": low, "Close": close},
        index=pd.date_range("2026-01-01", periods=len(close), freq="h"),
    )


def config(**overrides):
    values = {"left_bars": 1, "right_bars": 1, "min_bars": 5}
    values.update(overrides)
    return StructureConfig(**values)


def test_detects_confirmed_swing_high_and_low():
    frame = make_candles(
        [10, 12, 15, 12, 11, 13, 10],
        [8, 9, 10, 8, 7, 9, 6],
        [9, 11, 12, 10, 9, 11, 8],
    )
    result = analyze_market_structure(frame, config())
    assert any(point.kind == "HIGH" and point.index == 2 for point in result.swings)
    assert any(point.kind == "LOW" and point.index == 4 for point in result.swings)


def test_swing_is_not_reported_until_right_bars_have_closed():
    frame = make_candles(
        [10, 12, 15, 12, 11],
        [8, 9, 10, 8, 7],
        [9, 11, 12, 10, 9],
    )
    result = analyze_market_structure(frame, config())
    high = next(point for point in result.swings if point.kind == "HIGH")
    assert high.index == 2
    assert high.confirmed_at == 3


def test_close_above_swing_high_creates_bullish_bos():
    frame = make_candles(
        [10, 12, 15, 12, 13, 16, 17],
        [8, 9, 10, 8, 9, 11, 12],
        [9, 11, 12, 11, 12, 15.5, 16],
    )
    result = analyze_market_structure(frame, config())
    assert result.latest_event is not None
    assert result.latest_event.kind == "BOS"
    assert result.latest_event.direction == "BULLISH"
    assert result.direction == "BULLISH"


def test_break_against_existing_bias_is_choch():
    frame = make_candles(
        [10, 12, 15, 12, 13, 16, 14, 13, 12, 11],
        [8, 9, 10, 8, 9, 11, 9, 7, 6, 5],
        [9, 11, 12, 11, 12, 15.5, 12, 8, 7, 6],
    )
    result = analyze_market_structure(frame, config())
    assert any(event.kind == "BOS" and event.direction == "BULLISH" for event in result.events)
    assert result.latest_event is not None
    assert result.latest_event.kind == "CHOCH"
    assert result.latest_event.direction == "BEARISH"


def test_wick_through_level_without_close_does_not_create_event():
    frame = make_candles(
        [10, 12, 15, 16, 14, 13],
        [8, 9, 10, 8, 9, 7],
        [9, 11, 12, 14, 12, 11],
    )
    result = analyze_market_structure(frame, config())
    assert not any(event.direction == "BULLISH" for event in result.events)


def test_each_swing_level_is_consumed_after_one_break():
    frame = make_candles(
        [10, 12, 15, 12, 13, 16, 17, 18],
        [8, 9, 10, 8, 9, 11, 12, 13],
        [9, 11, 12, 11, 12, 15.5, 16, 17],
    )
    result = analyze_market_structure(frame, config())
    bullish_events = [event for event in result.events if event.direction == "BULLISH"]
    assert len(bullish_events) == 1


def test_rejects_insufficient_history():
    frame = make_candles([10, 11, 12, 11], [8, 9, 10, 8], [9, 10, 11, 9])
    with pytest.raises(ValueError, match="at least"):
        analyze_market_structure(frame, config())


def test_rejects_duplicate_or_unordered_index():
    frame = make_candles([10, 11, 12, 11, 10], [8, 9, 10, 8, 7], [9, 10, 11, 9, 8])
    frame.index = [0, 1, 1, 3, 4]
    with pytest.raises(ValueError, match="unique and increasing"):
        analyze_market_structure(frame, config())


def test_rejects_invalid_ohlc_relationship():
    frame = make_candles([10, 11, 12, 11, 10], [8, 9, 10, 8, 7], [9, 10, 13, 9, 8])
    with pytest.raises(ValueError, match="between High and Low"):
        analyze_market_structure(frame, config())


def test_equal_highs_do_not_create_ambiguous_swing_pivot():
    frame = make_candles(
        [10, 15, 15, 12, 11],
        [8, 9, 10, 8, 7],
        [9, 12, 13, 10, 9],
    )
    result = analyze_market_structure(frame, config())
    assert not any(point.kind == "HIGH" for point in result.swings)


def test_break_buffer_requires_close_beyond_level_plus_buffer():
    frame = make_candles(
        [10, 12, 15, 12, 13, 16],
        [8, 9, 10, 8, 9, 11],
        [9, 11, 12, 11, 12, 15.2],
    )
    result = analyze_market_structure(frame, config(break_buffer=0.5))
    assert not any(event.direction == "BULLISH" for event in result.events)
