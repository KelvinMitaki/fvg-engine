# Strategy Hypothesis Canvas — <id>

- **ID / version:** `<family>-v0`
- **Status:** `candidate | researching | backtesting | demo_forward | promoted | archived`
- **Owner:** `kelvin`
- **Created / updated:** `YYYY-MM-DD`

## 1. Edge hypothesis
- What inefficiency or risk premium is being harvested?
- Who is systematically on the other side, and why does the edge persist?
- Why should it continue after costs and crowding?

## 2. Universe and data
- Instruments / asset classes:
- Data source and snapshot/version:
- Timeframe(s):
- Session / timezone conventions:
- History depth and data-quality caveats:

## 3. Mechanical specification (no discretion)
- **Signal:** exact formulas and bar-close confirmation rules.
- **Entry:** order type, price reference, entry window, filters.
- **Exit:** stop loss, take profit, time/session exit, trailing/breakeven.
- **Position sizing / risk:** per-trade risk, max positions, portfolio caps.
- **Re-entry / cooldown rules:**
- **Parameters:** names, defaults, allowed sweep ranges (one factor at a time).

## 4. Cost model and capacity
- Spread (per symbol/session), commission, swap/rollover, slippage assumption.
- Round-trip cost in `R` and as % of hypothesised gross edge.
- Capacity / account-size constraints.

## 5. Expected behaviour
- Expected trade frequency and typical holding period:
- Expected win rate / payoff / expectancy shape:
- Which regimes should help or hurt (trend/range, high/low vol, sessions)?
- Correlation expectation vs FVG and other portfolio strategies:

## 6. Pre-registered validation plan
- Development window:
- Validation window:
- Untouched holdout:
- Null benchmark (randomised entries / permutation):
- Robustness checks (cost stress, delay, parameter plateau, symbols):
- Minimum sample: backtest trades / forward trades / duration:

## 7. Kill criteria
- Statistical gate failures:
- Drawdown / drift failure limits:
- Operational failure conditions:

## 8. Decision log

| Date | Version | Change | Result / evidence | Decision |
|---|---|---|---|---|
| | | | | |
