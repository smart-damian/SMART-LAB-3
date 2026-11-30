import pandas as pd
import pytest

from intelligence.confirmation import (
    ConfirmationConfig,
    confirm_market_move,
)


def candles(direction="BULLISH", volume=200.0):
    rows = []
    price = 100.0
    for i in range(25):
        step = 1.0 if direction == "BULLISH" else -1.0
        open_ = price
        close = price + step * 0.8
        rows.append((open_, max(open_, close) + 0.2, min(open_, close) - 0.2, close, 100.0))
        price = close
    rows[-1] = (
        price - (0.8 if direction == "BULLISH" else -0.8),
        price + 0.2,
        price - 0.2,
        price if direction == "BULLISH" else price,
        volume,
    )
    # Ensure the final candle is directional and closes near its directional extreme.
    if direction == "BULLISH":
        rows[-1] = (price - 0.8, price, price - 1.0, price, volume)
    else:
        rows[-1] = (price + 0.8, price + 1.0, price, price, volume)
    return pd.DataFrame(
        rows, columns=["Open", "High", "Low", "Close", "Volume"],
        index=pd.date_range("2026-01-01", periods=len(rows), freq="h"),
    )


def config(**overrides):
    values = {"momentum_lookback": 3, "volume_period": 10}
    values.update(overrides)
    return ConfirmationConfig(**values)


def test_confirms_bullish_candle_momentum_and_volume():
    result = confirm_market_move(candles("BULLISH"), "BULLISH", config())
    assert result.confirmed
    assert result.score == pytest.approx(1.0)
    assert set(result.evidence) == {
        "directional_candle_strength", "momentum", "volume_expansion"
    }


def test_confirms_bearish_candle_momentum_and_volume():
    result = confirm_market_move(candles("BEARISH"), "BEARISH", config())
    assert result.confirmed
    assert result.direction == "BEARISH"


def test_opposite_direction_does_not_confirm():
    result = confirm_market_move(candles("BULLISH"), "BEARISH", config())
    assert not result.confirmed


def test_volume_expansion_is_required_by_default_score():
    result = confirm_market_move(candles("BULLISH", volume=100), "BULLISH", config())
    assert not result.confirmed
    assert result.volume_confirmed is False


def test_volume_can_be_disabled():
    result = confirm_market_move(
        candles("BULLISH", volume=100), "BULLISH",
        config(use_volume=False, min_score=1.0),
    )
    assert result.confirmed
    assert result.volume_ratio is None


def test_optional_timeframe_alignment_contributes_to_score():
    result = confirm_market_move(
        candles("BULLISH"), "BULLISH", config(min_score=0.75),
        timeframe_directions={"1h": "BULLISH", "4h": "BULLISH", "1d": "BEARISH"},
    )
    assert result.timeframe_agreement == pytest.approx(2 / 3)
    assert result.timeframe_confirmed


def test_timeframe_disagreement_is_reported():
    result = confirm_market_move(
        candles("BULLISH"), "BULLISH", config(min_score=1.0),
        timeframe_directions={"1h": "BEARISH", "4h": "NEUTRAL"},
    )
    assert result.timeframe_confirmed is False
    assert not result.confirmed


def test_rejects_invalid_direction():
    with pytest.raises(ValueError, match="BULLISH or BEARISH"):
        confirm_market_move(candles(), "LONG", config())


def test_rejects_missing_volume_when_enabled():
    data = candles().drop(columns=["Volume"])
    with pytest.raises(ValueError, match="Volume"):
        confirm_market_move(data, "BULLISH", config())


def test_rejects_invalid_ohlc_range():
    data = candles()
    data.loc[data.index[-1], "High"] = 1.0
    with pytest.raises(ValueError, match="High below Low"):
        confirm_market_move(data, "BULLISH", config())


def test_rejects_duplicate_or_unsorted_index():
    data = candles()
    data.index = [pd.Timestamp("2026-01-01")] * len(data)
    with pytest.raises(ValueError, match="unique and increasing"):
        confirm_market_move(data, "BULLISH", config())


def test_rejects_negative_volume():
    data = candles()
    data.loc[data.index[-1], "Volume"] = -1
    with pytest.raises(ValueError, match="non-negative"):
        confirm_market_move(data, "BULLISH", config())


def test_rejects_bad_config_thresholds():
    with pytest.raises(ValueError, match="between 0 and 1"):
        ConfirmationConfig(min_score=1.5)


def test_rejects_bad_timeframe_direction():
    with pytest.raises(ValueError, match="timeframe directions"):
        confirm_market_move(
            candles(), "BULLISH", config(),
            timeframe_directions={"4h": "UP"},
        )


def test_returns_score_and_explanatory_reason():
    result = confirm_market_move(candles(), "BULLISH", config())
    assert 0 <= result.score <= 1
    assert "score" in result.reason
