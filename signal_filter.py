"""Configurable moving-average trend filter for BUY/SELL signals."""
from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from pathlib import Path

import pandas as pd

SUPPORTED_MA_TYPES = ("SMA", "EMA", "WMA", "RMA")
SUPPORTED_TIMEFRAMES = ("5m", "15m", "30m", "1h", "4h", "1d")


@dataclass(frozen=True)
class SMAFilterConfig:
    """Moving-average settings; legacy class names remain for compatibility."""

    enabled: bool = True
    fast_period: int = 50
    slow_period: int = 200
    close_column: str = "Close"
    fast_type: str = "SMA"
    slow_type: str = "SMA"
    timeframes: dict[str, bool] = field(default_factory=dict)
    ema_rma_warmup_multiplier: int = 1

    def __post_init__(self):
        if not isinstance(self.enabled, bool):
            raise ValueError("moving_average.enabled must be true or false")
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
                raise ValueError(f"{name} must be one of: {', '.join(SUPPORTED_MA_TYPES)}")
            object.__setattr__(self, name, value.upper())
        if (not isinstance(self.ema_rma_warmup_multiplier, int)
                or isinstance(self.ema_rma_warmup_multiplier, bool)
                or self.ema_rma_warmup_multiplier < 1):
            raise ValueError("ema_rma_warmup_multiplier must be a positive integer")
        if not isinstance(self.timeframes, dict):
            raise ValueError("timeframes must be an object of timeframe switches")
        unknown = set(self.timeframes) - set(SUPPORTED_TIMEFRAMES)
        if unknown:
            raise ValueError(f"unsupported timeframe(s): {', '.join(sorted(unknown))}")
        if any(not isinstance(value, bool) for value in self.timeframes.values()):
            raise ValueError("every timeframe switch must be true or false")

    @property
    def minimum_history(self) -> int:
        """Minimum completed candles required by both configured averages."""
        fast_required = self.fast_period * (
            self.ema_rma_warmup_multiplier if self.fast_type in ("EMA", "RMA") else 1
        )
        slow_required = self.slow_period * (
            self.ema_rma_warmup_multiplier if self.slow_type in ("EMA", "RMA") else 1
        )
        return max(fast_required, slow_required)

    def for_timeframe(self, timeframe: str) -> "SMAFilterConfig":
        """Return an effective config with global and per-timeframe switches applied."""
        if timeframe not in SUPPORTED_TIMEFRAMES:
            raise ValueError(f"unsupported moving-average timeframe: {timeframe}")
        timeframe_enabled = self.timeframes.get(timeframe, True)
        return replace(self, enabled=self.enabled and timeframe_enabled)

    @classmethod
    def from_json(cls, path: str | Path) -> "SMAFilterConfig":
        try:
            with Path(path).open(encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"cannot load moving-average configuration: {exc}") from exc
        if not isinstance(data, dict):
            raise ValueError("moving-average config must be a JSON object")
        # New MARKET-STATE format, with legacy SMART-LAB-3 formats still accepted.
        section = data.get("moving_average")
        if section is None:
            section = data.get("ma_trend_filter", data.get("sma_trend_filter"))
        if not isinstance(section, dict):
            raise ValueError("config must contain a moving_average object")
        try:
            return cls(**section)
        except TypeError as exc:
            raise ValueError(f"invalid moving_average settings: {exc}") from exc


@dataclass(frozen=True)
class SMATrend:
    """Trend result; legacy class name retained for compatibility."""

    fast_value: float
    slow_value: float
    direction: str  # BULLISH, BEARISH, or NEUTRAL


def calculate_moving_average(
    values: pd.Series, period: int, ma_type: str, warmup_multiplier: int = 1
) -> float | None:
    """Calculate a supported average; EMA/RMA may require additional warm-up history."""
    kind = ma_type.upper()
    if kind not in SUPPORTED_MA_TYPES:
        raise ValueError(f"unsupported moving-average type: {ma_type}")
    if not isinstance(warmup_multiplier, int) or isinstance(warmup_multiplier, bool) or warmup_multiplier < 1:
        raise ValueError("warmup_multiplier must be a positive integer")
    required = period * warmup_multiplier if kind in ("EMA", "RMA") else period
    if len(values) < required:
        return None
    if kind == "SMA":
        result = values.rolling(period, min_periods=period).mean().iloc[-1]
    elif kind == "EMA":
        result = values.ewm(span=period, adjust=False, min_periods=required).mean().iloc[-1]
    elif kind == "WMA":
        weights = pd.Series(range(1, period + 1), dtype="float64")
        result = values.rolling(period, min_periods=period).apply(
            lambda window: float((window * weights.to_numpy()).sum() / weights.sum()),
            raw=True,
        ).iloc[-1]
    else:
        # Wilder's moving average (also commonly called SMMA).
        result = values.ewm(alpha=1 / period, adjust=False, min_periods=required).mean().iloc[-1]
    return None if pd.isna(result) else float(result)


def calculate_sma_trend(candles: pd.DataFrame, config: SMAFilterConfig) -> SMATrend | None:
    """Calculate configured fast/slow averages; None means insufficient/invalid data."""
    if not config.enabled or config.close_column not in candles.columns:
        return None
    close = pd.to_numeric(candles[config.close_column], errors="coerce").dropna()
    fast = calculate_moving_average(
        close, config.fast_period, config.fast_type, config.ema_rma_warmup_multiplier
    )
    slow = calculate_moving_average(
        close, config.slow_period, config.slow_type, config.ema_rma_warmup_multiplier
    )
    if fast is None or slow is None:
        return None
    direction = "BULLISH" if fast > slow else "BEARISH" if fast < slow else "NEUTRAL"
    return SMATrend(fast, slow, direction)


def filter_alerts_by_sma(alerts: list, trend: SMATrend | None,
                         config: SMAFilterConfig) -> list:
    """Keep only signal directions aligned with the configured moving-average trend."""
    if not config.enabled or trend is None:
        # Fail open when MA data is unavailable: original scanner signals survive warm-up.
        return alerts
    if trend.direction == "NEUTRAL":
        return []
    if trend.direction == "BULLISH":
        return [alert for alert in alerts if alert.signal == "BUY"]
    return [alert for alert in alerts if alert.signal == "SELL"]


MovingAverageFilterConfig = SMAFilterConfig
MovingAverageTrend = SMATrend
calculate_ma_trend = calculate_sma_trend
filter_alerts_by_ma = filter_alerts_by_sma
