"""Unified, analysis-only orchestration for the intelligence engines.

The caller may optionally supply a direction for confirmation analysis. The
integration layer never infers a trade direction or creates execution signals.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any, Literal, Mapping

import pandas as pd

from intelligence.confirmation import (
    ConfirmationConfig,
    ConfirmationResult,
    confirm_market_move,
)
from intelligence.liquidity import LiquidityConfig, LiquidityResult, analyze_liquidity
from intelligence.regime import RegimeConfig, RegimeResult, classify_regime
from intelligence.structure import StructureConfig, StructureResult

RequestedDirection = Literal["BULLISH", "BEARISH"]


@dataclass(frozen=True)
class IntelligenceConfig:
    """Configuration bundle for all four intelligence layers."""

    regime: RegimeConfig = field(default_factory=RegimeConfig)
    liquidity: LiquidityConfig = field(default_factory=LiquidityConfig)
    confirmation: ConfirmationConfig = field(default_factory=ConfirmationConfig)

    @classmethod
    def from_mapping(cls, values: Mapping[str, Any]) -> "IntelligenceConfig":
        """Build the complete configuration from strict nested mappings."""
        if not isinstance(values, Mapping):
            raise ValueError("intelligence configuration must be an object")
        allowed = {"regime", "structure", "liquidity", "confirmation"}
        unknown = set(values) - allowed
        if unknown:
            raise ValueError(f"unknown intelligence configuration sections: {sorted(unknown)}")

        def section(name: str) -> dict[str, Any]:
            value = values.get(name, {})
            if not isinstance(value, Mapping):
                raise ValueError(f"{name} configuration must be an object")
            return dict(value)

        def build(config_type, settings):
            allowed_fields = {item.name for item in fields(config_type)}
            unknown_fields = set(settings) - allowed_fields
            if unknown_fields:
                raise ValueError(
                    f"unknown {config_type.__name__} settings: {sorted(unknown_fields)}"
                )
            return config_type(**settings)

        structure = build(StructureConfig, section("structure"))
        liquidity_values = section("liquidity")
        if "structure" in liquidity_values:
            raise ValueError(
                "put structure settings in the top-level 'structure' section"
            )
        liquidity_fields = {item.name for item in fields(LiquidityConfig)} - {"structure"}
        unknown_liquidity_fields = set(liquidity_values) - liquidity_fields
        if unknown_liquidity_fields:
            raise ValueError(
                "unknown LiquidityConfig settings: "
                f"{sorted(unknown_liquidity_fields)}"
            )
        liquidity = LiquidityConfig(structure=structure, **liquidity_values)
        return cls(
            regime=build(RegimeConfig, section("regime")),
            liquidity=liquidity,
            confirmation=build(ConfirmationConfig, section("confirmation")),
        )

    @classmethod
    def from_json(cls, path: str | Path) -> "IntelligenceConfig":
        """Load and validate all intelligence settings from a JSON file."""
        with Path(path).open("r", encoding="utf-8") as handle:
            values = json.load(handle)
        if not isinstance(values, dict):
            raise ValueError("intelligence config JSON must contain an object")
        return cls.from_mapping(values)


@dataclass(frozen=True)
class IntelligenceResult:
    """One consolidated view of the independent analysis-layer results."""

    regime: RegimeResult
    structure: StructureResult
    liquidity: LiquidityResult
    confirmation: ConfirmationResult | None
    requested_direction: RequestedDirection | None
    observations: tuple[str, ...]


def analyze_market_intelligence(
    candles: pd.DataFrame,
    direction: RequestedDirection | None = None,
    config: IntelligenceConfig = IntelligenceConfig(),
    timeframe_directions: Mapping[str, str] | None = None,
) -> IntelligenceResult:
    """Run regime, structure, liquidity, and optional directional confirmation.

    Pass one symbol/timeframe of completed candles in chronological order.
    direction is optional and caller-supplied; without it, confirmation is
    omitted rather than guessed. If supplied, candles must also satisfy the
    OHLCV requirements of ConfirmationConfig.

    This function is analysis-only. It does not scan symbols, create BUY/SELL
    signals, send alerts, or interact with an exchange.
    """
    if direction not in (None, "BULLISH", "BEARISH"):
        raise ValueError("direction must be BULLISH, BEARISH, or None")
    if not isinstance(config, IntelligenceConfig):
        raise ValueError("config must be an IntelligenceConfig")
    if direction is None and timeframe_directions is not None:
        raise ValueError("timeframe_directions requires an explicit direction")

    regime = classify_regime(candles, config.regime)
    liquidity = analyze_liquidity(candles, config.liquidity)
    # Liquidity analysis already runs structure with the same StructureConfig.
    # Reuse that exact result instead of recalculating it.
    structure = liquidity.structure

    confirmation = None
    if direction is not None:
        confirmation = confirm_market_move(
            candles,
            direction=direction,
            config=config.confirmation,
            timeframe_directions=timeframe_directions,
        )
    observations = (
        f"Regime: {regime.regime.value} — {regime.reason}",
        f"Structure: {structure.direction} — {structure.reason}",
        f"Liquidity: {liquidity.reason}",
        (
            f"Confirmation: {confirmation.reason}"
            if confirmation is not None
            else "Confirmation: not evaluated; no direction was supplied."
        ),
    )
    return IntelligenceResult(
        regime=regime,
        structure=structure,
        liquidity=liquidity,
        confirmation=confirmation,
        requested_direction=direction,
        observations=observations,
    )
