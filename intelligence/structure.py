"""Deterministic market-structure analysis from completed OHLC candles.

Swing points are only exposed after their right-hand confirmation window has
closed. BOS/CHoCH events require a candle close beyond the latest confirmed
swing level. This module is informational and never creates trade signals.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Literal

import numpy as np
import pandas as pd


StructureDirection = Literal["BULLISH", "BEARISH", "NEUTRAL"]
SwingKind = Literal["HIGH", "LOW"]
EventKind = Literal["BOS", "CHOCH", "AMBIGUOUS_BREAK"]


@dataclass(frozen=True)
class StructureConfig:
    """Settings for confirmed swing detection and structure-break analysis."""

    high_column: str = "High"
    low_column: str = "Low"
    close_column: str = "Close"
    left_bars: int = 3
    right_bars: int = 3
    min_bars: int = 30
    break_buffer: float = 0.0

    def __post_init__(self) -> None:
        for name in ("left_bars", "right_bars", "min_bars"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        if self.min_bars < self.left_bars + self.right_bars + 1:
            raise ValueError("min_bars must fit the swing confirmation window")
        if (
            isinstance(self.break_buffer, bool)
            or not isinstance(self.break_buffer, (int, float))
            or not isfinite(self.break_buffer)
            or self.break_buffer < 0
        ):
            raise ValueError("break_buffer must be a finite, non-negative number")
        for name in ("high_column", "low_column", "close_column"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-empty column name")
        if len({self.high_column, self.low_column, self.close_column}) != 3:
            raise ValueError("OHLC column names must be distinct")


@dataclass(frozen=True)
class SwingPoint:
    kind: SwingKind
    index: int
    confirmed_at: int
    timestamp: object
    price: float


@dataclass(frozen=True)
class StructureEvent:
    kind: EventKind
    direction: StructureDirection
    index: int
    timestamp: object
    level: float
    swing_index: int


@dataclass(frozen=True)
class StructureResult:
    direction: StructureDirection
    swings: tuple[SwingPoint, ...]
    events: tuple[StructureEvent, ...]
    latest_event: StructureEvent | None
    last_swing_high: SwingPoint | None
    last_swing_low: SwingPoint | None
    reason: str


def _validate_candles(df: pd.DataFrame, config: StructureConfig) -> pd.DataFrame:
    if not isinstance(df, pd.DataFrame):
        raise ValueError("candles must be a pandas DataFrame")
    columns = [config.high_column, config.low_column, config.close_column]
    missing = set(columns) - set(df.columns)
    if missing:
        raise ValueError(f"missing OHLC columns: {sorted(missing)}")

    data = df[columns].copy()
    if len(data) < config.min_bars:
        raise ValueError(f"need at least {config.min_bars} candles, got {len(data)}")
    if not data.index.is_monotonic_increasing or not data.index.is_unique:
        raise ValueError("candle index must be unique and increasing")
    data = data.apply(pd.to_numeric, errors="coerce")
    if data.isna().any().any():
        raise ValueError("OHLC data must contain finite numeric values")
    if not np.isfinite(data.to_numpy(dtype=float)).all():
        raise ValueError("OHLC data must contain finite numeric values")
    high, low, close = (
        data[config.high_column],
        data[config.low_column],
        data[config.close_column],
    )
    if (high < low).any():
        raise ValueError("found candle with High below Low")
    if ((close > high) | (close < low)).any():
        raise ValueError("Close must be between High and Low")
    if (data <= 0).any().any():
        raise ValueError("OHLC prices must be positive")
    data.columns = ["High", "Low", "Close"]
    return data.astype(float)


def _is_unique_extreme(window: pd.Series, center: int, kind: SwingKind) -> bool:
    value = float(window.iloc[center])
    others = window.drop(window.index[center])
    if kind == "HIGH":
        return value > float(others.max())
    return value < float(others.min())


def analyze_market_structure(
    df: pd.DataFrame,
    config: StructureConfig = StructureConfig(),
) -> StructureResult:
    """Analyze confirmed swings and close-confirmed BOS/CHoCH events.

    The caller must pass one symbol/timeframe of completed candles in
    chronological order. A pivot at position p is confirmed only when its
    right_bars future candles are present.
    """
    data = _validate_candles(df, config)
    swings: list[SwingPoint] = []
    events: list[StructureEvent] = []
    active_high: SwingPoint | None = None
    active_low: SwingPoint | None = None
    high_consumed = False
    low_consumed = False
    direction: StructureDirection = "NEUTRAL"

    first_confirmation = config.left_bars + config.right_bars
    for current in range(first_confirmation, len(data)):
        pivot = current - config.right_bars
        start = pivot - config.left_bars
        end = pivot + config.right_bars
        window = data.iloc[start:end + 1]

        if _is_unique_extreme(window["High"], config.left_bars, "HIGH"):
            point = SwingPoint(
                kind="HIGH",
                index=pivot,
                confirmed_at=current,
                timestamp=data.index[pivot],
                price=float(data["High"].iloc[pivot]),
            )
            swings.append(point)
            active_high = point
            high_consumed = False

        if _is_unique_extreme(window["Low"], config.left_bars, "LOW"):
            point = SwingPoint(
                kind="LOW",
                index=pivot,
                confirmed_at=current,
                timestamp=data.index[pivot],
                price=float(data["Low"].iloc[pivot]),
            )
            swings.append(point)
            active_low = point
            low_consumed = False

        close = float(data["Close"].iloc[current])
        broke_high = (
            active_high is not None
            and not high_consumed
            and close > active_high.price + config.break_buffer
        )
        broke_low = (
            active_low is not None
            and not low_consumed
            and close < active_low.price - config.break_buffer
        )

        if broke_high and broke_low:
            event = StructureEvent(
                kind="AMBIGUOUS_BREAK",
                direction="NEUTRAL",
                index=current,
                timestamp=data.index[current],
                level=close,
                swing_index=-1,
            )
            high_consumed = True
            low_consumed = True
            direction = "NEUTRAL"
            events.append(event)
        elif broke_high:
            event_direction: StructureDirection = "BULLISH"
            event_kind: EventKind = "CHOCH" if direction == "BEARISH" else "BOS"
            event = StructureEvent(
                kind=event_kind,
                direction=event_direction,
                index=current,
                timestamp=data.index[current],
                level=active_high.price,
                swing_index=active_high.index,
            )
            high_consumed = True
            direction = event_direction
            events.append(event)
        elif broke_low:
            event_direction = "BEARISH"
            event_kind = "CHOCH" if direction == "BULLISH" else "BOS"
            event = StructureEvent(
                kind=event_kind,
                direction=event_direction,
                index=current,
                timestamp=data.index[current],
                level=active_low.price,
                swing_index=active_low.index,
            )
            low_consumed = True
            direction = event_direction
            events.append(event)

    last_high = next((item for item in reversed(swings) if item.kind == "HIGH"), None)
    last_low = next((item for item in reversed(swings) if item.kind == "LOW"), None)
    reason = (
        f"{len(swings)} confirmed swing point(s), {len(events)} structure event(s)."
        if swings else "No confirmed swing points were found in the supplied history."
    )
    return StructureResult(
        direction=direction,
        swings=tuple(swings),
        events=tuple(events),
        latest_event=events[-1] if events else None,
        last_swing_high=last_high,
        last_swing_low=last_low,
        reason=reason,
    )
