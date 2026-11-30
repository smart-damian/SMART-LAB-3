"""Configurable moving-average trend filter for BUY/SELL signals."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import pandas as pd


@dataclass(frozen=True)
class SMAFilterConfig:
    enabled: bool = True
    fast_period: int = 50
    slow_period: int = 200
    close_column: str = "Close"

    def __post_init__(self):
        if not isinstance(self.enabled, bool):
            raise ValueError("sma_trend_filter.enabled must be true or false")
        if not isinstance(self.fast_period, int) or isinstance(self.fast_period, bool) or self.fast_period < 1:
            raise ValueError("fast_period must be a positive integer")
        if not isinstance(self.slow_period, int) or isinstance(self.slow_period, bool) or self.slow_period < 2:
            raise ValueError("slow_period must be an integer of at least 2")
        if self.fast_period >= self.slow_period:
            raise ValueError("fast_period must be less than slow_period")
        if not isinstance(self.close_column, str) or not self.close_column:
            raise ValueError("close_column must be a non-empty string")

    @classmethod
    def from_json(cls, path: str | Path) -> "SMAFilterConfig":
        try:
            with Path(path).open(encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"cannot load signal configuration: {exc}") from exc
        if not isinstance(data, dict):
            raise ValueError("signal config must be a JSON object")
        section = data.get("sma_trend_filter")
        if not isinstance(section, dict):
            raise ValueError("signal config must contain a sma_trend_filter object")
        try:
            return cls(**section)
        except TypeError as exc:
            raise ValueError(f"invalid sma_trend_filter settings: {exc}") from exc


@dataclass(frozen=True)
class SMATrend:
    fast_value: float
    slow_value: float
    direction: str  # BULLISH, BEARISH, or NEUTRAL


def calculate_sma_trend(candles: pd.DataFrame, config: SMAFilterConfig) -> SMATrend | None:
    """Calculate both SMAs from completed candles; None means insufficient/invalid data."""
    if not config.enabled:
        return None
    if config.close_column not in candles.columns:
        return None
    close = pd.to_numeric(candles[config.close_column], errors="coerce").dropna()
    if len(close) < config.slow_period:
        return None
    fast = float(close.rolling(config.fast_period).mean().iloc[-1])
    slow = float(close.rolling(config.slow_period).mean().iloc[-1])
    if pd.isna(fast) or pd.isna(slow):
        return None
    direction = "BULLISH" if fast > slow else "BEARISH" if fast < slow else "NEUTRAL"
    return SMATrend(fast, slow, direction)


def filter_alerts_by_sma(alerts: list, trend: SMATrend | None,
                         config: SMAFilterConfig) -> list:
    """Keep only directions aligned with the configured SMA trend."""
    if not config.enabled:
        return alerts
    if trend is None or trend.direction == "NEUTRAL":
        return []
    if trend.direction == "BULLISH":
        return [alert for alert in alerts if alert.signal == "BUY"]
    return [alert for alert in alerts if alert.signal == "SELL"]
