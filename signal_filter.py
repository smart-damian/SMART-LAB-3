"""Configurable moving-average trend filter for BUY/SELL signals."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

SUPPORTED_MA_TYPES = ("SMA", "EMA", "WMA", "RMA")


@dataclass(frozen=True)
class SMAFilterConfig:
    """Moving-average settings; the legacy class name is kept for compatibility."""

    enabled: bool = True
    fast_period: int = 50
    slow_period: int = 200
    close_column: str = "Close"
    fast_type: str = "SMA"
    slow_type: str = "SMA"

    def __post_init__(self):
        if not isinstance(self.enabled, bool):
            raise ValueError("ma_trend_filter.enabled must be true or false")
        for name, value, minimum in (
            ("fast_period", self.fast_period, 1),
            ("slow_period", self.slow_period, 2),
        ):
            if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
                raise ValueError(f"{name} must be an integer of at least {minimum}")
        if self.fast_period >= self.slow_period:
            raise ValueError("fast_period must be less than slow_period")
        if not isinstance(self.close_column, str) or not self.close_column:
            raise ValueError("close_column must be a non-empty string")
        for name, value in (("fast_type", self.fast_type), ("slow_type", self.slow_type)):
            if not isinstance(value, str) or value.upper() not in SUPPORTED_MA_TYPES:
                raise ValueError(
                    f"{name} must be one of: {', '.join(SUPPORTED_MA_TYPES)}"
                )
            object.__setattr__(self, name, value.upper())

    @classmethod
    def from_json(cls, path: str | Path) -> "SMAFilterConfig":
        try:
            with Path(path).open(encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"cannot load signal configuration: {exc}") from exc
        if not isinstance(data, dict):
            raise ValueError("signal config must be a JSON object")
        # Accept the old section name so existing user configuration keeps working.
        section = data.get("ma_trend_filter", data.get("sma_trend_filter"))
        if not isinstance(section, dict):
            raise ValueError("signal config must contain a ma_trend_filter object")
        try:
            return cls(**section)
        except TypeError as exc:
            raise ValueError(f"invalid ma_trend_filter settings: {exc}") from exc


@dataclass(frozen=True)
class SMATrend:
    """Trend result; legacy class name retained for compatibility."""

    fast_value: float
    slow_value: float
    direction: str  # BULLISH, BEARISH, or NEUTRAL


def calculate_moving_average(values: pd.Series, period: int, ma_type: str) -> float | None:
    """Calculate a supported moving average using the latest completed close."""
    kind = ma_type.upper()
    if len(values) < period:
        return None
    if kind == "SMA":
        result = values.rolling(period, min_periods=period).mean().iloc[-1]
    elif kind == "EMA":
        result = values.ewm(span=period, adjust=False, min_periods=period).mean().iloc[-1]
    elif kind == "WMA":
        weights = pd.Series(range(1, period + 1), dtype="float64")
        result = values.rolling(period, min_periods=period).apply(
            lambda window: float((window * weights.to_numpy()).sum() / weights.sum()),
            raw=True,
        ).iloc[-1]
    elif kind == "RMA":
        # Wilder's moving average (also commonly called SMMA).
        result = values.ewm(alpha=1 / period, adjust=False, min_periods=period).mean().iloc[-1]
    else:
        raise ValueError(f"unsupported moving-average type: {ma_type}")
    return None if pd.isna(result) else float(result)


def calculate_sma_trend(candles: pd.DataFrame, config: SMAFilterConfig) -> SMATrend | None:
    """Calculate configured fast/slow averages; None means insufficient/invalid data."""
    if not config.enabled or config.close_column not in candles.columns:
        return None
    close = pd.to_numeric(candles[config.close_column], errors="coerce").dropna()
    if len(close) < config.slow_period:
        return None
    fast = calculate_moving_average(close, config.fast_period, config.fast_type)
    slow = calculate_moving_average(close, config.slow_period, config.slow_type)
    if fast is None or slow is None:
        return None
    direction = "BULLISH" if fast > slow else "BEARISH" if fast < slow else "NEUTRAL"
    return SMATrend(fast, slow, direction)


def filter_alerts_by_sma(alerts: list, trend: SMATrend | None,
                         config: SMAFilterConfig) -> list:
    """Keep only signal directions aligned with the configured moving-average trend."""
    if not config.enabled or trend is None:
        # Fail open when MA data is unavailable: the underlying scanner signal
        # remains valid, and the MA layer must not suppress it during warm-up.
        return alerts
    if trend.direction == "NEUTRAL":
        return []
    if trend.direction == "BULLISH":
        return [alert for alert in alerts if alert.signal == "BUY"]
    return [alert for alert in alerts if alert.signal == "SELL"]


# Descriptive aliases for new code; legacy imports remain valid.
MovingAverageFilterConfig = SMAFilterConfig
MovingAverageTrend = SMATrend
calculate_ma_trend = calculate_sma_trend
filter_alerts_by_ma = filter_alerts_by_sma
