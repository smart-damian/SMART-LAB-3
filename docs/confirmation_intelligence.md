# Confirmation Intelligence

Confirmation Intelligence evaluates evidence for a direction already identified
by another analysis layer or by the caller. It does not discover setups, issue
BUY/SELL signals, send alerts, or place orders.

## Evidence evaluated

- **Directional candle strength:** candle body relative to its full range,
  candle direction, and close location within the candle.
- **Momentum:** percentage movement over the configured lookback.
- **Volume expansion:** latest volume relative to the mean of the preceding
  completed candles. The current candle is excluded from the baseline.
- **Timeframe alignment:** optional agreement among caller-supplied timeframe
  directions. No timeframe candles are fetched or resampled by this module.

## Usage

```python
from intelligence.confirmation import ConfirmationConfig, confirm_market_move

config = ConfirmationConfig(
    momentum_lookback=3,
    volume_period=20,
    min_body_ratio=0.50,
    min_close_position=0.70,
    min_volume_ratio=1.20,
    min_score=0.75,
)
result = confirm_market_move(
    closed_ohlcv,
    direction="BULLISH",
    config=config,
    timeframe_directions={"1h": "BULLISH", "4h": "BULLISH"},
)
print(result.confirmed, result.score, result.evidence, result.reason)
```

## Configuration

- `momentum_lookback`: number of prior candles used for momentum.
- `volume_period`: number of prior candles used for the volume baseline.
- `min_body_ratio`: minimum candle body / candle range.
- `min_close_position`: required close location for the requested direction
  (for bearish candles, the mirrored lower portion is used).
- `min_momentum_pct`: minimum directional percentage movement.
- `min_volume_ratio`: latest volume divided by the prior-volume mean.
- `min_score`: minimum proportion of evaluated evidence checks that pass.
- `use_volume`: disable volume evidence when reliable volume is unavailable.
- `min_timeframe_agreement`: minimum proportion of supplied timeframe
  directions matching the requested direction.

## Interpretation and limitations

1. Supply one symbol/timeframe of completed OHLCV candles in chronological order.
2. The direction is an input. The module does not decide whether a setup exists.
3. Timeframe directions must be computed externally from completed candles.
4. A high score is evidence alignment, not a probability of success.
5. No execution, alerting, or existing BUY/SELL logic is modified.
