# Liquidity Intelligence

The liquidity engine is a deterministic, analysis-only layer built on confirmed
market-structure swing points. It identifies equal-high/equal-low areas and
records wick sweeps only when the same completed candle closes back through the
pool's mean level. It does not create BUY/SELL alerts or place orders.

## Concepts

- **Buy-side liquidity (BSL):** a pool above a group of nearby confirmed swing highs.
- **Sell-side liquidity (SSL):** a pool below a group of nearby confirmed swing lows.
- **Equal highs/lows:** at least `min_touches` unique confirmed swing points whose
  total price range is within `equal_level_tolerance_pct`.
- **Bearish BSL sweep:** price trades above the pool's upper boundary (plus any
  configured buffer), then closes below the pool's mean level.
- **Bullish SSL sweep:** price trades below the pool's lower boundary (minus any
  configured buffer), then closes above the pool's mean level.

## Usage

```python
from intelligence.liquidity import LiquidityConfig, analyze_liquidity
from intelligence.structure import StructureConfig

config = LiquidityConfig(
    structure=StructureConfig(left_bars=3, right_bars=3, min_bars=30),
    equal_level_tolerance_pct=0.001,
    min_touches=2,
    sweep_buffer_pct=0.0,
)
result = analyze_liquidity(closed_candles, config)

print(result.pools)
print(result.latest_sweep)
print(result.latest_sweep.preceding_structure_event if result.latest_sweep else None)
```

## Configuration

- `structure`: swing detection settings; defaults to the structure engine's
  `StructureConfig`.
- `equal_level_tolerance_pct`: maximum total range of grouped swing prices,
  expressed as a fraction of the pool's midpoint (0.001 = 0.1%).
- `min_touches`: minimum number of confirmed swing points required.
- `sweep_buffer_pct`: additional fractional distance beyond the pool boundary
  required for a sweep.

## Important limitations

1. Pass one symbol/timeframe of completed candles in chronological order.
2. The pool is not eligible for sweep detection until all of its swing points
   have been confirmed by their right-hand candles.
3. Sweeps require a wick beyond the pool and a close back through its mean level;
   a wick alone or a close that remains beyond the level is not a sweep.
4. The result includes the latest preceding BOS/CHoCH event as context. It does
   not infer that a sweep caused a structure break.
5. Equal levels are heuristic liquidity areas, not verified resting orders.
6. These events are observations, not predictions or trade instructions.
