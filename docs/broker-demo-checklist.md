# Broker / Demo Evaluation Checklist

Goal: pick one broker demo for the clean-slate forward test. Do not fund live accounts yet.
Shortlist based on MT5, index CFD coverage, metals coverage and EA-friendly execution:
**IC Markets, Pepperstone, FP Markets, Exness** (verify onboarding entity and withdrawals for Kenya).

## Instruments required

Indices: US30, US100 (may be `USTEC`/`NAS100`), US500, US2000
Metals: XAUUSD, XAGUSD, XPTUSD
Energy: USOIL (may be `XTIUSD`/`WTIUSD`/`USOIL`)
FX: EURUSD, GBPUSD, USDCAD, USDJPY, USDCHF, NZDUSD, AUDUSD

## Per broker, record

- [ ] Account entity + regulation for Kenya; leverage; account currency (prefer USD)
- [ ] MT5 demo login/server; demo expiry/inactivity policy
- [ ] Exact symbol names and suffixes for every required instrument
- [ ] Whether all instruments are available on one account type; availability of two demo accounts
- [ ] Spread at London open, NY open, and rollover (sample multiple days; not holiday week)
- [ ] Commission per lot (round turn) and total cost incl. spread
- [ ] Contract size, tick size/value, min/max lot, lot step
- [ ] Minimum stop distance / freeze level; order filling modes
- [ ] Swap long/short; triple swap day; dividend adjustments for index CFDs
- [ ] Historical M1 bars depth and real tick history availability (for tester)
- [ ] Server time/timezone; DST behaviour
- [ ] EA/automated trading allowed; any restrictions (scalping/news trading)
- [ ] Demo vs live execution differences / order rejection messages
- [ ] XPTUSD spread and trading hours — expect wide; record best/worst and around rollover
- [ ] USOIL spread/session hours and expiry/roll behaviour

## Spread guard idea

Regardless of broker, add a mechanical rule, e.g. `skip if spread > max_spread_points[instrument]` or `spread > x% of SL distance / ATR`. Decide after demo measurements.
