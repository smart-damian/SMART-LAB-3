"""Deterministic market-regime classification.

The classifier uses closed OHLC candles and reports one of:
TRENDING_UP, TRENDING_DOWN, RANGING, HIGH_VOLATILITY,
TRANSITIONAL, or UNCERTAIN.

It deliberately does not generate BUY/SELL signals. Callers should pass candles
from one symbol and one timeframe, with the still-forming candle removed.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

import pandas as pd


class MarketRegime(str, Enum):
    TRENDING_UP = "TRENDING_UP"
    TRENDING_DOWN = "TRENDING_DOWN"
    RANGING = "RANGING"
    HIGH_VOLATILITY = "HIGH_VOLATILITY"
    TRANSITIONAL = "TRANSITIONAL"
    UNCERTAIN = "UNCERTAIN"


@dataclass(frozen=True)
class RegimeConfig:
    fast_ema: int = 20
    slow_ema: int = 50
    adx_period: int = 14
    slope_lookback: int = 5
    trend_adx: float = 22.0
    range_adx: float = 18.0
    high_volatility_ratio: float = 1.8
    volatility_baseline: int = 50
    min_bars: int = 80

    def __post_init__(self) -> None:
        if min(self.fast_ema, self.slow_ema, self.adx_period,
               self.slope_lookback, self.volatility_baseline,
               self.min_bars) < 1:
            raise ValueError("periods and min_bars must be positive")
        if self.fast_ema >= self.slow_ema:
            raise ValueError("fast_ema must be smaller than slow_ema")
        if self.range_adx >= self.trend_adx:
            raise ValueError("range_adx must be smaller than trend_adx")
        if self.high_volatility_ratio <= 1:
            raise ValueError("high_volatility_ratio must be greater than 1")


@dataclass(frozen=True)
class RegimeResult:
    regime: MarketRegime
    close: float
    ema_fast: float
    ema_slow: float
    adx: float
    atr: float
    atr_baseline: float
    volatility_ratio: float
    trend_direction: str
    trend_strength: str
    reason: str


def _validate_ohlc(df: pd.DataFrame, config: RegimeConfig) -> pd.DataFrame:
    required = {"High", "Low", "Close"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"missing OHLC columns: {sorted(missing)}")
    clean = df[["High", "Low", "Close"]].copy().dropna()
    if len(clean) < config.min_bars:
        raise ValueError(
            f"need at least {config.min_bars} complete candles, got {len(clean)}"
        )
    if (clean["High"] < clean["Low"]).any():
        raise ValueError("found candle with High below Low")
    if ((clean["Close"] > clean["High"]) | (clean["Close"] < clean["Low"])).any():
        raise ValueError("Close must be between High and Low")
    if (clean[["High", "Low", "Close"]] <= 0).any().any():
        raise ValueError("OHLC prices must be positive")
    return clean.astype(float)


def _wilder(series: pd.Series, period: int) -> pd.Series:
    """Wilder moving average, seeded by the first full window of valid values."""
    values = series.to_numpy(dtype=float)
    out = [float("nan")] * len(values)
    seed_end = None
    for end in range(period - 1, len(values)):
        window = values[end - period + 1:end + 1]
        if all(pd.notna(value) for value in window):
            seed_end = end
            break
    if seed_end is None:
        return pd.Series(out, index=series.index, dtype=float)

    seed_start = seed_end - period + 1
    previous = sum(values[seed_start:seed_end + 1]) / period
    out[seed_end] = previous
    for i in range(seed_end + 1, len(values)):
        value = values[i]
        if pd.isna(value):
            continue
        previous = (previous * (period - 1) + value) / period
        out[i] = previous
    return pd.Series(out, index=series.index, dtype=float)


def _true_range(df: pd.DataFrame) -> pd.Series:
    previous_close = df["Close"].shift(1)
    return pd.concat(
        [
            df["High"] - df["Low"],
            (df["High"] - previous_close).abs(),
            (df["Low"] - previous_close).abs(),
        ],
        axis=1,
    ).max(axis=1)


def _adx(df: pd.DataFrame, period: int) -> pd.Series:
    up = df["High"].diff()
    down = -df["Low"].diff()
    plus_dm = up.where((up > down) & (up > 0), 0.0)
    minus_dm = down.where((down > up) & (down > 0), 0.0)
    tr = _true_range(df)
    # First candle has no previous close/directional movement.
    tr.iloc[0] = float("nan")
    plus_dm.iloc[0] = float("nan")
    minus_dm.iloc[0] = float("nan")
    atr = _wilder(tr, period)
    plus_smoothed = _wilder(plus_dm, period)
    minus_smoothed = _wilder(minus_dm, period)
    plus_di = 100.0 * plus_smoothed / atr.replace(0, float("nan"))
    minus_di = 100.0 * minus_smoothed / atr.replace(0, float("nan"))
    raw_denominator = plus_di + minus_di
    dx = 100.0 * (plus_di - minus_di).abs() / raw_denominator.replace(0, float("nan"))
    # Zero directional movement means DX=0 (a flat market), not missing data.
    dx = dx.mask(raw_denominator.eq(0), 0.0)
    return _wilder(dx, period)


def classify_regime(
    df: pd.DataFrame, config: RegimeConfig = RegimeConfig()
) -> RegimeResult:
    """Classify the latest candle using historical data only.

    The caller is responsible for excluding any still-forming candle. The
    volatility baseline is shifted one bar so the current ATR is not included
    in its own comparison.
    """
    data = _validate_ohlc(df, config)
    close = data["Close"]
    ema_fast = close.ewm(span=config.fast_ema, adjust=False).mean()
    ema_slow = close.ewm(span=config.slow_ema, adjust=False).mean()
    atr_series = _wilder(_true_range(data), config.adx_period)
    adx_series = _adx(data, config.adx_period)

    latest_atr = float(atr_series.iloc[-1])
    baseline = atr_series.shift(1).rolling(
        config.volatility_baseline,
        min_periods=config.volatility_baseline,
    ).median().iloc[-1]
    latest_adx = float(adx_series.iloc[-1])
    if pd.isna(latest_atr) or pd.isna(baseline) or pd.isna(latest_adx):
        raise ValueError("not enough valid history to calculate regime features")
    if baseline <= 0:
        raise ValueError("volatility baseline is zero")

    fast_now = float(ema_fast.iloc[-1])
    slow_now = float(ema_slow.iloc[-1])
    slow_then = float(ema_slow.iloc[-1 - config.slope_lookback])
    slope = slow_now - slow_then
    aligned_up = fast_now > slow_now and slope > 0
    aligned_down = fast_now < slow_now and slope < 0
    ratio = latest_atr / float(baseline)

    if ratio >= config.high_volatility_ratio:
        regime = MarketRegime.HIGH_VOLATILITY
        reason = (
            f"ATR is {ratio:.2f}x its prior {config.volatility_baseline}-bar median; "
            "volatility override takes priority over direction."
        )
    elif latest_adx < config.range_adx:
        regime = MarketRegime.RANGING
        reason = f"ADX {latest_adx:.1f} is below the ranging threshold {config.range_adx:.1f}."
    elif latest_adx >= config.trend_adx and aligned_up:
        regime = MarketRegime.TRENDING_UP
        reason = "ADX confirms strength and fast/slow EMA alignment plus slow-EMA slope are bullish."
    elif latest_adx >= config.trend_adx and aligned_down:
        regime = MarketRegime.TRENDING_DOWN
        reason = "ADX confirms strength and fast/slow EMA alignment plus slow-EMA slope are bearish."
    else:
        regime = MarketRegime.TRANSITIONAL
        reason = "Trend strength or EMA direction/slope alignment is inconclusive."

    direction = "UP" if aligned_up else "DOWN" if aligned_down else "MIXED"
    strength = "STRONG" if latest_adx >= config.trend_adx else (
        "WEAK" if latest_adx < config.range_adx else "MODERATE"
    )
    return RegimeResult(
        regime=regime,
        close=float(close.iloc[-1]),
        ema_fast=fast_now,
        ema_slow=slow_now,
        adx=latest_adx,
        atr=latest_atr,
        atr_baseline=float(baseline),
        volatility_ratio=ratio,
        trend_direction=direction,
        trend_strength=strength,
        reason=reason,
    )
