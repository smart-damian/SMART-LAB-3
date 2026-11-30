# Market regime configuration

The Market Regime Detection Engine is configured through `config/market_regime.json`. Load it with `RegimeConfig.from_json("config/market_regime.json")` and pass the result to `classify_regime(dataframe, config)`. If no config is passed, the Python defaults are used.

## Settings

| Key | Purpose | Default |
|---|---|---:|
| `high_column`, `low_column`, `close_column` | OHLC input column names | `High`, `Low`, `Close` |
| `fast_ema`, `slow_ema` | EMA periods; fast must be smaller | 20, 50 |
| `adx_period` | Wilder ADX/ATR period | 14 |
| `slope_lookback` | Bars used to measure slow EMA slope | 5 |
| `volatility_baseline` | Prior ATR observations in baseline | 50 |
| `min_bars` | Minimum complete candles required | 80 |
| `trend_adx` | ADX at/above which a trend can qualify | 22 |
| `range_adx` | ADX below which market can qualify as ranging | 18 |
| `high_volatility_ratio` | Current ATR / prior baseline trigger | 1.8 |
| `ema_adjust` | Pandas EMA adjustment mode | false |
| `volatility_detection_enabled` | Enable volatility classification | true |
| `volatility_has_priority` | Let volatility override trend/range | true |
| `ranging_detection_enabled` | Enable ranging classification | true |
| `trend_detection_enabled` | Enable directional trend classification | true |
| `require_ema_alignment` | Require fast EMA above/below slow EMA | true |
| `require_slope_confirmation` | Require slow EMA slope confirmation | true |
| `volatility_baseline_method` | Prior ATR baseline: `median` or `mean` | `median` |

All period values must be positive integers. `fast_ema` must be less than `slow_ema`; `range_adx` must be less than `trend_adx`; and the volatility ratio must be greater than 1. Unknown JSON keys are rejected to catch spelling mistakes.

Example:

```python
from intelligence.regime import RegimeConfig, classify_regime

config = RegimeConfig.from_json("config/market_regime.json")
result = classify_regime(closed_candles, config)
print(result.regime, result.reason)
```

The caller must pass closed candles only. This engine remains analysis-only and does not create or execute trades.

The multi-timeframe scanner now uses the complete `config/intelligence.json`
file by default so it can display regime, structure, liquidity, and optional
confirmation analysis together. The older `--regime-config` scanner option
remains available for regime-only output.
