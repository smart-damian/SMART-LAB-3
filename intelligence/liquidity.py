"""Deterministic liquidity-pool and sweep analysis from completed OHLC candles.

Equal confirmed swing highs/lows approximate buy-side/sell-side liquidity pools.
A sweep is recorded only when price trades beyond a pool and the candle closes
back through its level. This module is informational and never creates trades.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from math import isfinite
from typing import Literal

import pandas as pd

from intelligence.structure import (
    StructureConfig,
    StructureEvent,
    StructureResult,
    analyze_market_structure,
)

LiquiditySide = Literal["BUY_SIDE", "SELL_SIDE"]
SweepDirection = Literal["BULLISH", "BEARISH"]


@dataclass(frozen=True)
class LiquidityConfig:
    """Settings for equal-level grouping and wick-sweep confirmation."""

    structure: StructureConfig = field(default_factory=StructureConfig)
    equal_level_tolerance_pct: float = 0.001
    min_touches: int = 2
    sweep_buffer_pct: float = 0.0

    def __post_init__(self) -> None:
        for name in ("equal_level_tolerance_pct", "sweep_buffer_pct"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{name} must be a finite non-negative number")
            if not isfinite(value) or value < 0:
                raise ValueError(f"{name} must be a finite non-negative number")
        if self.equal_level_tolerance_pct >= 1:
            raise ValueError("equal_level_tolerance_pct must be less than 1")
        if isinstance(self.min_touches, bool) or not isinstance(self.min_touches, int) or self.min_touches < 2:
            raise ValueError("min_touches must be an integer of at least 2")


@dataclass(frozen=True)
class LiquidityPool:
    side: LiquiditySide
    level: float
    lower_bound: float
    upper_bound: float
    touches: int
    swing_indices: tuple[int, ...]
    confirmed_at: int


@dataclass(frozen=True)
class LiquiditySweep:
    side: LiquiditySide
    direction: SweepDirection
    index: int
    timestamp: object
    level: float
    extreme: float
    close: float
    pool_touches: int
    preceding_structure_event: StructureEvent | None


@dataclass(frozen=True)
class LiquidityResult:
    pools: tuple[LiquidityPool, ...]
    sweeps: tuple[LiquiditySweep, ...]
    latest_sweep: LiquiditySweep | None
    structure: StructureResult
    reason: str


def _group_levels(points, side: LiquiditySide, config: LiquidityConfig) -> list[LiquidityPool]:
    """Greedily group nearby confirmed swing prices without chaining wide bands."""
    candidates = sorted(points, key=lambda point: point.price)
    groups: list[list] = []
    for point in candidates:
        if not groups:
            groups.append([point])
            continue
        current = groups[-1]
        low = min(item.price for item in current)
        high = max(item.price for item in current)
        proposed_low = min(low, point.price)
        proposed_high = max(high, point.price)
        midpoint = (proposed_low + proposed_high) / 2.0
        if (proposed_high - proposed_low) / midpoint <= config.equal_level_tolerance_pct:
            current.append(point)
        else:
            groups.append([point])

    pools = []
    for group in groups:
        if len(group) < config.min_touches:
            continue
        prices = [point.price for point in group]
        lower, upper = min(prices), max(prices)
        pools.append(
            LiquidityPool(
                side=side,
                level=sum(prices) / len(prices),
                lower_bound=lower,
                upper_bound=upper,
                touches=len(group),
                swing_indices=tuple(sorted(point.index for point in group)),
                confirmed_at=max(point.confirmed_at for point in group),
            )
        )
    return pools


def analyze_liquidity(
    candles: pd.DataFrame,
    config: LiquidityConfig = LiquidityConfig(),
) -> LiquidityResult:
    """Find equal-high/low pools and close-confirmed sweeps.

    Input must contain one symbol/timeframe of completed candles in chronological
    order. Buy-side liquidity sits above equal highs; sell-side liquidity sits
    below equal lows. A sweep requires a wick beyond the pool and a close back
    through its mean level. No future candle is used to confirm a sweep.
    """
    structure = analyze_market_structure(candles, config.structure)
    highs = [point for point in structure.swings if point.kind == "HIGH"]
    lows = [point for point in structure.swings if point.kind == "LOW"]
    pools = (
        _group_levels(highs, "BUY_SIDE", config)
        + _group_levels(lows, "SELL_SIDE", config)
    )
    data = candles[[config.structure.high_column, config.structure.low_column,
                    config.structure.close_column]]
    sweeps: list[LiquiditySweep] = []

    for pool in pools:
        prior_events = [event for event in structure.events if event.index <= len(data) - 1]
        preceding = None
        for current in range(pool.confirmed_at + 1, len(data)):
            high = float(data[config.structure.high_column].iloc[current])
            low = float(data[config.structure.low_column].iloc[current])
            close = float(data[config.structure.close_column].iloc[current])
            if pool.side == "BUY_SIDE":
                swept = high > pool.upper_bound * (1.0 + config.sweep_buffer_pct)
                rejected = close < pool.level
                direction: SweepDirection = "BEARISH"
                extreme = high
            else:
                swept = low < pool.lower_bound * (1.0 - config.sweep_buffer_pct)
                rejected = close > pool.level
                direction = "BULLISH"
                extreme = low
            if not (swept and rejected):
                continue
            preceding = next(
                (event for event in reversed(prior_events) if event.index < current),
                None,
            )
            sweeps.append(
                LiquiditySweep(
                    side=pool.side,
                    direction=direction,
                    index=current,
                    timestamp=data.index[current],
                    level=pool.level,
                    extreme=extreme,
                    close=close,
                    pool_touches=pool.touches,
                    preceding_structure_event=preceding,
                )
            )
            # A pool is treated as consumed after its first confirmed sweep.
            break

    sweeps.sort(key=lambda event: event.index)
    reason = (
        f"{len(pools)} liquidity pool(s), {len(sweeps)} confirmed sweep(s)."
        if pools else "No equal-high or equal-low liquidity pools met the touch threshold."
    )
    return LiquidityResult(
        pools=tuple(pools),
        sweeps=tuple(sweeps),
        latest_sweep=sweeps[-1] if sweeps else None,
        structure=structure,
        reason=reason,
    )
