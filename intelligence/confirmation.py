"""Directional confirmation evidence from completed OHLCV candles.

This module evaluates a direction supplied by the caller. It does not discover
trade setups, create BUY/SELL signals, send alerts, or place orders.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Literal, Mapping

import numpy as np
import pandas as pd

ConfirmationDirection = Literal["BULLISH", "BEARISH"]


@dataclass(frozen=True)
class ConfirmationConfig:
    """Thresholds for candle, momentum, volume, and optional timeframe evidence."""

    open_column: str = "Open"
    high_column: str = "High"
    low_column: str = "Low"
    close_column: str = "Close"
    volume_column: str = "Volume"
    momentum_lookback: int = 3
    volume_period: int = 20
    min_body_ratio: float = 0.50
    min_close_position: float = 0.70
    min_momentum_pct: float = 0.0
    min_volume_ratio: float = 1.20
    min_score: float = 0.75
    use_volume: bool = True
    min_timeframe_agreement: float = 0.60

    def __post_init__(self) -> None:
        for name in ("momentum_lookback", "volume_period"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        for name in (
            "min_body_ratio", "min_close_position", "min_score",
            "min_timeframe_agreement",
        ):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{name} must be a finite number between 0 and 1")
            if not isfinite(value) or not 0 <= value <= 1:
                raise ValueError(f"{name} must be a finite number between 0 and 1")
        for name in ("min_momentum_pct", "min_volume_ratio"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{name} must be a finite non-negative number")
            if not isfinite(value) or value < 0:
                raise ValueError(f"{name} must be a finite non-negative number")
        columns = (
            self.open_column, self.high_column, self.low_column,
            self.close_column, self.volume_column,
        )
        if any(not isinstance(value, str) or not value.strip() for value in columns):
            raise ValueError("OHLCV column names must be non-empty strings")
        if len(set(columns)) != len(columns):
            raise ValueError("OHLCV column names must be distinct")


@dataclass(frozen=True)
class ConfirmationResult:
    direction: ConfirmationDirection
    confirmed: bool
    score: float
    candle_strength: bool
    body_ratio: float
    close_position: float
    momentum_confirmed: bool
    momentum_pct: float
    volume_confirmed: bool | None
    volume_ratio: float | None
    timeframe_agreement: float | None
    timeframe_confirmed: bool | None
    evidence: tuple[str, ...]
    reason: str


def _validate_candles(candles: pd.DataFrame, config: ConfirmationConfig) -> pd.DataFrame:
    if not isinstance(candles, pd.DataFrame):
        raise ValueError("candles must be a pandas DataFrame")
    columns = [
        config.open_column, config.high_column, config.low_column,
        config.close_column,
    ]
    if config.use_volume:
        columns.append(config.volume_column)
    missing = set(columns) - set(candles.columns)
    if missing:
        raise ValueError(f"missing OHLCV columns: {sorted(missing)}")
    data = candles[columns].copy()
    minimum = config.momentum_lookback + 1
    if config.use_volume:
        minimum = max(minimum, config.volume_period + 1)
    if len(data) < minimum:
        raise ValueError(f"need at least {minimum} candles, got {len(data)}")
    if not data.index.is_monotonic_increasing or not data.index.is_unique:
        raise ValueError("candle index must be unique and increasing")
    data = data.apply(pd.to_numeric, errors="coerce")
    if data.isna().any().any() or not np.isfinite(data.to_numpy(dtype=float)).all():
        raise ValueError("OHLCV data must contain finite numeric values")
    high, low = data[config.high_column], data[config.low_column]
    open_, close = data[config.open_column], data[config.close_column]
    if (high < low).any():
        raise ValueError("found candle with High below Low")
    if ((open_ > high) | (open_ < low) | (close > high) | (close < low)).any():
        raise ValueError("Open and Close must be between High and Low")
    if (data[[config.open_column, config.high_column, config.low_column, config.close_column]] <= 0).any().any():
        raise ValueError("OHLC prices must be positive")
    if config.use_volume and (data[config.volume_column] < 0).any():
        raise ValueError("Volume must be non-negative")
    data.columns = ["Open", "High", "Low", "Close"] + (["Volume"] if config.use_volume else [])
    return data.astype(float)


def confirm_market_move(
    candles: pd.DataFrame,
    direction: ConfirmationDirection,
    config: ConfirmationConfig = ConfirmationConfig(),
    timeframe_directions: Mapping[str, str] | None = None,
) -> ConfirmationResult:
    """Score evidence for a caller-supplied direction using completed candles.

    Optional timeframe_directions maps timeframe labels (for example "1h" or
    "4h") to BULLISH, BEARISH, or NEUTRAL. The caller is responsible for
    supplying completed candles and already-computed timeframe directions.
    """
    if direction not in ("BULLISH", "BEARISH"):
        raise ValueError("direction must be BULLISH or BEARISH")
    data = _validate_candles(candles, config)
    latest = data.iloc[-1]
    candle_range = float(latest["High"] - latest["Low"])
    body = abs(float(latest["Close"] - latest["Open"]))
    body_ratio = body / candle_range if candle_range > 0 else 0.0
    close_position = (
        (float(latest["Close"]) - float(latest["Low"])) / candle_range
        if candle_range > 0 else 0.5
    )
    if direction == "BULLISH":
        candle_direction_matches = latest["Close"] > latest["Open"]
        close_position_matches = close_position >= config.min_close_position
        momentum_pct = (
            float(latest["Close"]) / float(data["Close"].iloc[-1 - config.momentum_lookback]) - 1
        ) * 100
        momentum_confirmed = momentum_pct > 0 and momentum_pct >= config.min_momentum_pct
    else:
        candle_direction_matches = latest["Close"] < latest["Open"]
        close_position_matches = close_position <= (1.0 - config.min_close_position)
        momentum_pct = (
            float(data["Close"].iloc[-1 - config.momentum_lookback]) / float(latest["Close"]) - 1
        ) * 100
        momentum_confirmed = momentum_pct > 0 and momentum_pct >= config.min_momentum_pct

    candle_strength = (
        candle_direction_matches
        and body_ratio >= config.min_body_ratio
        and close_position_matches
    )
    checks = [candle_strength, momentum_confirmed]
    evidence = []
    if candle_strength:
        evidence.append("directional_candle_strength")
    if momentum_confirmed:
        evidence.append("momentum")
    volume_ratio = None
    volume_confirmed = None
    if config.use_volume:
        baseline = float(data["Volume"].iloc[-1 - config.volume_period:-1].mean())
        current_volume = float(latest["Volume"])
        volume_ratio = current_volume / baseline if baseline > 0 else 0.0
        volume_confirmed = volume_ratio >= config.min_volume_ratio
        checks.append(volume_confirmed)
        if volume_confirmed:
            evidence.append("volume_expansion")

    agreement = None
    timeframe_confirmed = None
    if timeframe_directions is not None:
        if not isinstance(timeframe_directions, Mapping) or not timeframe_directions:
            raise ValueError("timeframe_directions must be a non-empty mapping when supplied")
        values = list(timeframe_directions.values())
        if any(value not in ("BULLISH", "BEARISH", "NEUTRAL") for value in values):
            raise ValueError("timeframe directions must be BULLISH, BEARISH, or NEUTRAL")
        agreement = sum(value == direction for value in values) / len(values)
        timeframe_confirmed = agreement >= config.min_timeframe_agreement
        checks.append(timeframe_confirmed)
        if timeframe_confirmed:
            evidence.append("timeframe_alignment")

    score = sum(checks) / len(checks)
    confirmed = candle_strength and momentum_confirmed and score >= config.min_score
    reason = (
        f"{direction} evidence score {score:.2f} meets the configured threshold."
        if confirmed else
        f"{direction} evidence score {score:.2f} does not meet the configured confirmation rules."
    )
    return ConfirmationResult(
        direction=direction,
        confirmed=confirmed,
        score=score,
        candle_strength=candle_strength,
        body_ratio=body_ratio,
        close_position=close_position,
        momentum_confirmed=momentum_confirmed,
        momentum_pct=momentum_pct,
        volume_confirmed=volume_confirmed,
        volume_ratio=volume_ratio,
        timeframe_agreement=agreement,
        timeframe_confirmed=timeframe_confirmed,
        evidence=tuple(evidence),
        reason=reason,
    )
