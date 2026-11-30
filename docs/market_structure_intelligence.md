# Market Structure Intelligence

The structure engine is a deterministic, analysis-only module. It detects confirmed
swing highs/lows and close-confirmed breaks of those levels. It does not create BUY/SELL
alerts or place orders.

## Concepts

- **Swing high:** a candle whose high is strictly greater than the highs of the configured
  number of candles on both sides.
- **Swing low:** a candle whose low is strictly lower than the lows of the configured
  number of candles on both sides.
- **Confirmation delay:** a pivot is not known until all `right_bars` candles after it
  have closed. This prevents the engine from reporting an unconfirmed turning point.
- **BOS (Break of Structure):** a close beyond the latest confirmed swing level in the
  current direction or when no opposing direction has been established.
- **CHoCH (Change of Character):** a close-confirmed break in the direction opposite to
  the current structural bias.
- **Ambiguous break:** a single candle closes beyond both active swing levels. The engine
  records an ambiguous event and resets directional bias to NEUTRAL rather than guessing.

## Configuration

```python
from intelligence.structure import StructureConfig, analyze_market_structure

config = StructureConfig(
    left_bars=3,
    right_bars=3,
    min_bars=30,
    break_buffer=0.0,
)
result = analyze_market_structure(closed_candles, config)

print(result.direction)
print(result.latest_event)
print(result.last_swing_high, result.last_swing_low)
```

- `left_bars` and `right_bars` control pivot sensitivity and confirmation delay.
- `min_bars` is the minimum input history.
- `break_buffer` is an absolute price distance required beyond a swing level.
- OHLC column names can be customized for alternate data providers.

## Important limitations

1. Pass one symbol/timeframe at a time, in chronological order.
2. Remove the still-forming candle before calling the engine.
3. Equal highs/lows are not pivots: the candidate must be the unique extreme in its window.
4. Breaks require a candle close beyond the level; a wick alone is not enough.
5. Swing points and events are historical observations, not predictions or trade instructions.
6. The engine does not yet combine liquidity sweeps, volume confirmation or multi-timeframe
   structure. Those belong to later intelligence layers.
