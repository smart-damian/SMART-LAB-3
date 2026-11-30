"""Deterministic, configurable market-regime classification.

The classifier uses closed OHLC candles and reports one of:
TRENDING_UP, TRENDING_DOWN, RANGING, HIGH_VOLATILITY, TRANSITIONAL,
or UNCERTAIN. It does not generate BUY/SELL signals.

Pass one symbol/timeframe at a time and remove the still-forming candle.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, fields
from enum import Enum
from pathlib import Path
from typing import Any, Mapping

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
    """All user-adjustable inputs that affect regime calculations/classification."""

    # Input data
    high_column: str = "High"
    low_column: str = "Low"
    close_column: str = "Close"

    # Indicator periods
    fast_ema: int = 20
    slow_ema: int = 50
    adx_period: int = 14
    slope_lookback: int = 5
    volatility_baseline: int = 50
    min_bars: int = 80

    # Classification thresholds
    trend_adx: float = 22.0
    range_adx: float = 18.0
    high_volatility_ratio: float = 1.8

    # Calculation / decision switches
    ema_adjust: bool = False
    volatility_detection_enabled: bool = True
    volatility_has_priority: bool = True
    ranging_detection_enabled: bool = True
    trend_detection_enabled: bool = True
    require_ema_alignment: bool = True
    require_slope_confirmation: bool = True
    volatility_baseline_method: str = "median"  # "median" or "mean"

    def __post_init__(self) -> None:
        positive_ints = {
            "fast_ema": self.fast_ema,
            "slow_ema": self.slow_ema,
            "adx_period": self.adx_period,
            "slope_lookback": self.slope_lookback,
            "volatility_baseline": self.volatility_baseline,
            "min_bars": self.min_bars,
        }
        for name, value in positive_ints.items():
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        if self.fast_ema >= self.slow_ema:
            raise ValueError("fast_ema must be smaller than slow_ema")
        required_history = max(
            self.slow_ema,
            self.slope_lookback + 1,
            self.adx_period * 2,
            self.adx_period + self.volatility_baseline,
        )
        if self.min_bars < required_history:
            raise ValueError(
                f"min_bars must be at least {required_history} for the configured indicators"
            )
        if not 0 <= self.range_adx < self.trend_adx <= 100:
            raise ValueError("ADX thresholds must satisfy 0 <= range_adx < trend_adx <= 100")
        if self.high_volatility_ratio <= 1:
            raise ValueError("high_volatility_ratio must be greater than 1")
        if self.volatility_baseline_method not in {"median", "mean"}:
            raise ValueError("volatility_baseline_method must be 'median' or 'mean'")
        if not self.require_ema_alignment and not self.require_slope_confirmation:
            raise ValueError("at least one of require_ema_alignment or require_slope_confirmation must be enabled")
        for name in ("high_column", "low_column", "close_column"):
            if not isinstance(getattr(self, name), str) or not getattr(self, name).strip():
                raise ValueError(f"{name} must be a non-empty column name")
        if len({self.high_column, self.low_column, self.close_column}) != 3:
            raise ValueError("OHLC column names must be distinct")

    @classmethod
    def from_mapping(cls, values: Mapping[str, Any]) -> "RegimeConfig":
        """Build config from a mapping; reject misspelled/unknown settings."""
        allowed = {field.name for field in fields(cls)}
        unknown = set(values) - allowed
        if unknown:
            raise ValueError(f"unknown regime configuration keys: {sorted(unknown)}")
        return cls(**dict(values))

    @classmethod
    def from_json(cls, path: str | Path) -> "RegimeConfig":
        """Load settings from a JSON file."""
        config_path = Path(path)
        with config_path.open("r", encoding="utf-8") as handle:
            values = json.load(handle)
        if not isinstance(values, dict):
            raise ValueError("regime config JSON must contain an object")
        return cls.from_mapping(values)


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
    columns = [config.high_column, config.low_column, config.close_column]
    missing = set(columns) - set(df.columns)
    if missing:
        raise ValueError(f"missing OHLC columns: {sorted(missing)}")
    data = df[columns].copy().dropna()
    data.columns = ["High", "Low", "Close"]
    if len(data) < config.min_bars:
        raise ValueError(
            f"need at least {config.min_bars} complete candles, got {len(data)}"
        )
    if (data["High"] < data["Low"]).any():
        raise ValueError("found candle with High below Low")
    if ((data["Close"] > data["High"]) | (data["Close"] < data["Low"])).any():
        raise ValueError("Close must be between High and Low")
    if (data[["High", "Low", "Close"]] <= 0).any().any():
        raise ValueError("OHLC prices must be positive")
    return data.astype(float)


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
    tr.iloc[0] = float("nan")
    plus_dm.iloc[0] = float("nan")
    minus_dm.iloc[0] = float("nan")
    atr = _wilder(tr, period)
    plus_smoothed = _wilder(plus_dm, period)
    minus_smoothed = _wilder(minus_dm, period)
    plus_di = 100.0 * plus_smoothed / atr.replace(0, float("nan"))
    minus_di = 100.0 * minus_smoothed / atr.replace(0, float("nan"))
    denominator = plus_di + minus_di
    dx = 100.0 * (plus_di - minus_di).abs() / denominator.replace(0, float("nan"))
    dx = dx.mask(denominator.eq(0), 0.0)
    return _wilder(dx, period)


def classify_regime(
    df: pd.DataFrame, config: RegimeConfig = RegimeConfig()
) -> RegimeResult:
    """Classify the latest candle. Caller must exclude any forming candle."""
    data = _validate_ohlc(df, config)
    close = data["Close"]
    ema_fast = close.ewm(span=config.fast_ema, adjust=config.ema_adjust).mean()
    ema_slow = close.ewm(span=config.slow_ema, adjust=config.ema_adjust).mean()
    atr_series = _wilder(_true_range(data), config.adx_period)
    adx_series = _adx(data, config.adx_period)

    latest_atr = float(atr_series.iloc[-1])
    prior_atr = atr_series.shift(1).rolling(
        config.volatility_baseline,
        min_periods=config.volatility_baseline,
    )
    baseline_series = (
        prior_atr.median() if config.volatility_baseline_method == "median"
        else prior_atr.mean()
    )
    baseline = float(baseline_series.iloc[-1])
    latest_adx = float(adx_series.iloc[-1])
    if pd.isna(latest_atr) or pd.isna(baseline) or pd.isna(latest_adx):
        raise ValueError("not enough valid history to calculate regime features")
    if baseline <= 0:
        raise ValueError("volatility baseline is zero")

    fast_now = float(ema_fast.iloc[-1])
    slow_now = float(ema_slow.iloc[-1])
    slow_then = float(ema_slow.iloc[-1 - config.slope_lookback])
    slope = slow_now - slow_then
    aligned_up = fast_now > slow_now and (
        slope > 0 if config.require_slope_confirmation else True
    )
    aligned_down = fast_now < slow_now and (
        slope < 0 if config.require_slope_confirmation else True
    )
    if not config.require_ema_alignment:
        aligned_up = slope > 0 if config.require_slope_confirmation else latest_adx >= config.trend_adx
        aligned_down = slope < 0 if config.require_slope_confirmation else latest_adx >= config.trend_adx

    ratio = latest_atr / baseline
    volatility_triggered = (
        config.volatility_detection_enabled
        and ratio >= config.high_volatility_ratio
    )
    if volatility_triggered and config.volatility_has_priority:
        regime = MarketRegime.HIGH_VOLATILITY
        reason = (
            f"ATR is {ratio:.2f}x its prior {config.volatility_baseline}-bar "
            f"{config.volatility_baseline_method}; volatility override has priority."
        )
    elif config.ranging_detection_enabled and latest_adx < config.range_adx:
        regime = MarketRegime.RANGING
        reason = f"ADX {latest_adx:.1f} is below ranging threshold {config.range_adx:.1f}."
    elif (
        config.trend_detection_enabled
        and latest_adx >= config.trend_adx
        and aligned_up
    ):
        regime = MarketRegime.TRENDING_UP
        reason = "ADX confirms strength and configured bullish EMA/slope conditions are met."
    elif (
        config.trend_detection_enabled
        and latest_adx >= config.trend_adx
        and aligned_down
    ):
        regime = MarketRegime.TRENDING_DOWN
        reason = "ADX confirms strength and configured bearish EMA/slope conditions are met."
    elif volatility_triggered:
        regime = MarketRegime.HIGH_VOLATILITY
        reason = "Volatility threshold is exceeded; volatility priority is disabled."
    else:
        regime = MarketRegime.TRANSITIONAL
        reason = "Trend strength or configured direction conditions are inconclusive."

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
        atr_baseline=baseline,
        volatility_ratio=ratio,
        trend_direction=direction,
        trend_strength=strength,
        reason=reason,
    )
