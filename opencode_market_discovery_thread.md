# OpenCode Thread: Automated Trading Strategy Research Framework (Market Discovery)

- **Session ID:** `ses_d4e209f21ffdiX0ygxTZ570wlA`
- **Starting from seq:** `2361`
- **Ending at seq:** `3651`

---

## User (2026-12-27 10:33:19 EAT)

we need to answer one question. is the market algorithmically controlled or not. then work our way from there. if yes, we ditch everything we have (FVGs, OBs, trendlines, etc) and use unconventional ways to reverse engineer and get an edge using the info that we have. what im basically asking is, if the market is algorithmically controlled, is there no way we can use time and price data to reverse engineer and get an edge using other concepts, maybe math formulas etc. i don't care about ICT concepts or FVGs. i want unique, avant garde, unconventional approaches to get an edge, whether that is taking tick data from 3 years worth of data and using statistics and time windows and time series and Chaotic systems etc to try and get an edge or try and understand what the algo want to do etc and maybe get a repeatable pattern (not necessarily repeatable chart pattern with what candles show) but repeatable in a way that follows some formulas like a chaotic system or in a way that you agents recently solved riemann hypothesis On November 20, 2026 (Levent Alpöge with the help of claude and The proof was formalized in Lean) even tho prime numbers seem to occur randomly and we discovered that they follow a given pattern. if we take this approach, then we can crack the markets or get somewhere. you agents are really smart and we aren't using your abilities to the full potential. now, give me something or how to get started

I want us to fundamentally rethink how we're approaching algorithmic trading.

I think we're asking the wrong questions and potentially limiting ourselves by approaching the market through conventional trading concepts.

**I want us to investigate one fundamental question: Can we reverse-engineer exploitable mathematical structures in financial markets using time, price and other available market data?**

Here's what I'm thinking.

Forget everything we've been working with for a moment: FVGs, order blocks, trendlines, market structure, ICT, SMC, traditional indicators, etc.

I'm not attached to any of these concepts. If we discover that an entirely different approach has more potential, I'm perfectly happy to abandon everything we've built.

I want us to approach the market as an unknown mathematical system that we're trying to understand.

Consider the following possibilities:

1. **Time-series analysis:** Can we identify hidden relationships, dependencies, periodicities or recurring structures in historical price movements that aren't visible on conventional candlestick charts?

2. **Statistical analysis:** Can we extract 3–5 years of tick-level data and investigate conditional probabilities, statistical distributions, temporal dependencies and recurring behaviours across different time windows?

3. **Nonlinear mathematics and chaos theory:** Does market behaviour exhibit characteristics of nonlinear dynamical systems? Can we investigate attractors, recurrence patterns, entropy, fractal dimensions, phase transitions or other mathematical properties that might reveal underlying structure?

4. **Mathematical modelling:** Can we develop mathematical models or formulas that explain or predict certain aspects of price movement? Are there relationships between time, volatility, price displacement and other variables that we haven't considered?

5. **Algorithmic behaviour and market microstructure:** Can we infer anything about the behaviour of automated market participants, liquidity providers and execution algorithms from their observable footprints? Are there recurring behaviours or statistical signatures we can identify?

6. **Machine learning and computational discovery:** Can we use AI, statistical learning, evolutionary algorithms or other computational techniques to discover relationships and patterns that humans wouldn't naturally think to investigate?

These are examples, not limitations. I want you to explore approaches beyond what I've listed.

**The bigger question is this:**

If financial markets are heavily influenced by algorithms and automated participants, shouldn't there be an opportunity to study their collective behaviour, identify recurring statistical properties and potentially exploit those properties?

I'm not necessarily looking for conventional chart patterns that repeat visually. I'm interested in discovering relationships that might only become apparent through mathematical analysis, statistical modelling or computational experimentation.

For example, perhaps price movement has certain probabilistic properties within specific time windows. Perhaps seemingly random movements exhibit measurable dependencies. Perhaps volatility, time and price displacement interact in ways that can be modelled mathematically.

I don't know what the answer is. That's precisely why I want us to investigate.

**Here's what I expect from you:**

Don't simply give me another trading strategy or repackage existing trading concepts.

I want you to think like a quantitative researcher, mathematician, physicist and computational scientist trying to understand an unknown system.

Challenge the assumptions we're making about the market. Research unconventional approaches. Explore mathematical fields that aren't traditionally associated with retail trading. Formulate hypotheses, develop experiments, write code, analyse large datasets and look for statistically significant relationships.

Don't assume an approach is promising just because it sounds intellectually interesting. Every hypothesis must eventually face empirical testing.

We need to account for overfitting, data snooping, transaction costs, slippage and out-of-sample performance. I want genuine statistical evidence of an edge, not impressive-looking backtests.

I also want you to challenge my ideas where necessary rather than simply agree with them.

**Ultimately, I want us to discover something, not just learn what everyone else is already teaching.**

You agents have enormous computational, mathematical and analytical capabilities. I genuinely think we're underutilising them by repeatedly approaching the markets through the same conventional frameworks.

So, I want you to step back, think deeply about this problem and propose how we should approach it.

Where would you start? What mathematical fields, research methodologies, datasets and computational experiments would you explore first?

Don't give me a generic list of trading strategies. Give me a serious research direction that we can systematically investigate and potentially turn into a repeatable, measurable trading edge.

---

## OpenCode (2026-12-27 10:33:19 EAT)

**Short answer:** Markets are **heavily algorithmic**, but there is no good evidence that they are “controlled” by one hidden algorithm in the way that phrase implies. The productive question is not “is there an algorithm controlling price?” but:

> **“Which measurable statistical properties of tick-level price, volume, liquidity and timing reject a cost-adjusted random-walk/null model, consistently out of sample?”**

That question is testable. “Algorithmic control” as a premise is mostly unfalsifiable and can lead you into conspiracy-style pattern hunting. I would drop the old strategy concepts, but keep the research discipline — and start with microstructure and time-based empirical facts, not chaos theory or number-theory analogies.

---

## 1. Challenge the premise first

“The market is algorithmically controlled” mixes two very different claims:

1. **Algorithms participate heavily.** This is obviously true: market makers, execution algos, statistical funds, central-bank operations, index funds and HFT dominate short-term flow.
2. **One algorithm, or a coordinated group, intentionally controls price.** This is a much stronger claim. There are many competing algorithms with different objectives, risk limits, time horizons and information. Price is an aggregation of their interactions, not a single program’s output.

Even if a hidden deterministic process existed, we observe only a **noisy, high-dimensional, non-stationary projection** of it. That is very different from the Riemann hypothesis / Lean proof analogy:

- Prime numbers come from a fixed, exact mathematical definition with timeless axioms.
- Markets are adaptive: participants react to the pattern, liquidity changes, regimes shift, and the “rules” are not stationary.
- A proof is deductive; a market edge has to be **empirically estimated under noise, costs and out-of-sample decay**.
- I can’t verify the specific November 2026 claim you mentioned, and even if true, it is not a template for financial markets.

Also, “what the algo wants” is anthropomorphic. Better: **what statistical footprints do algorithmic participants leave, and are any of them predictable before costs?**

So: we don’t need to settle “controlled or not” first. We can treat it as a set of narrower hypotheses:

- Are there exploitable dependencies in tick returns/order flow?
- Are there recurring time-of-day / scheduled-flow effects?
- Are there cross-asset lead-lag relationships?
- Are there nonlinear/regime structures beyond volatility clustering?
- Are any of these strong enough to beat spread, commission, slippage and capacity limits?

---

## 2. What a real edge could look like

Not every edge is “predict direction.” A genuine edge could be:

- short-horizon directional probability after a specific order-flow condition;
- volatility/regime forecasting — trade only when expected range > cost;
- execution timing — save spread/slippage or enter before scheduled flows;
- liquidity provision / mean reversion after order-flow imbalance;
- cross-sectional relative value or lead-lag between related instruments;
- event/fixing/roll effects around known structural times.

The binding constraint is always: **does it survive realistic costs and is it stable out of sample?** Most microstructure edges are too fast or too small for a retail MT5 execution path. We should find that out empirically rather than assume.

---

## 3. Research pillars, ranked by what I would actually try first

### Pillar 1 — Market microstructure and event-time analysis _(highest priority)_

This is where algorithmic participation leaves the clearest footprints. It needs tick/quote/order-book data, not M5 candles.

Ideas to test:

- **Trade-sign autocorrelation**: do buy/sell aggressor trades cluster beyond chance? (Lee-Ready / tick-rule classification.)
- **Order-flow imbalance (OFI)**: does signed volume imbalance at second/minute scale predict the next few ticks/minutes after spread?
- **Microprice / queue imbalance**: bid/ask size and depth imbalance as short-horizon predictors (needs L2/quote size).
- **Hawkes / self-exciting point processes**: do trades arrive in clusters, and does the branching ratio differ by time of day or volatility?
- **Volume/dollar/range bars** vs calendar-time bars: does sampling by activity reveal structure hidden in fixed time?
- **Trade-size clustering, round numbers, sub-second timing**: signatures of execution algos slicing orders.
- **Realised volatility, spread, and price impact around large trades / liquidity gaps**.
- **Cancellation/replenishment dynamics** if L2 data is available.

This is the most promising area, but also the one where retail execution constraints matter most. We may discover a real statistical effect that is not capturable on MT5 — that is still valuable knowledge.

### Pillar 2 — Intraday seasonality, scheduled flows and calendar structure

This can be started immediately with our existing M5 data and extended with ticks.

Test:

- minute-of-day / hour-of-day distributions of return, volatility, range, tick volume and spread;
- session opens/closes, London fix windows (e.g. 16:00 London), central-bank/economic-calendar windows;
- day-of-week, week-of-month, month-end/quarter-end, futures expiry/roll, holiday effects;
- lead-lag around scheduled releases and fixings;
- whether volatility/seasonality is stable across 2020–2026 and across pairs.

These effects often have real structural causes (scheduled flows, fixings, liquidity provision), unlike “hidden algorithms.” They are also slower and more likely to fit retail execution than HFT effects.

### Pillar 3 — Cross-asset / network / information flow

Instead of looking at one series, model relationships:

- high-frequency lead-lag between related assets (EURUSD/GBPUSD, ES/NQ, BTC/ETH, futures vs spot);
- transfer entropy / Granger causality / mutual information at multiple horizons;
- correlation-matrix eigenvalues vs random-matrix theory, PCA/factor structure, rolling network centrality;
- currency-factor decomposition and cross-sectional residual mean reversion;
- whether order flow in one instrument predicts another at horizons accessible to us.

Much high-frequency lead-lag is arbitraged at millisecond scale; we should test whether any lag survives at 1s–5m horizons after costs. If not, drop it.

### Pillar 4 — Nonlinear dynamics / statistical physics as diagnostic tools

Worth investigating, but **not as a starting religion**. I would use these to ask whether the process is more structured than a linear/volatility-clustering null:

- Hurst exponent / DFA / multifractal spectrum;
- permutation entropy / sample entropy / approximate entropy;
- recurrence quantification analysis (recurrence rate, determinism, laminarity);
- Takens delay embedding, correlation dimension, Lyapunov exponent estimates;
- regime-switching / change-point detection / hidden Markov models;
- rough-volatility style scaling and volatility-of-volatility;
- surrogate-data tests (phase-randomised / IAAFT) to distinguish genuine nonlinear dependence from linear autocorrelation and volatility clustering.

My prior: on liquid FX/index data we will mostly find **volatility clustering, heavy tails, intraday seasonality and regime shifts** — not a low-dimensional chaotic attractor that lets us forecast price from three coordinates. But testing that with surrogate data is a legitimate experiment. If we find a stable nonlinear predictor, great; if not, we have ruled out a class of ideas.

### Pillar 5 — Computational discovery / ML / symbolic regression

Use this **after** building a clean event-time dataset and simple baselines. Otherwise ML will just overfit noise.

Suitable methods:

- symbolic regression / genetic programming on engineered microstructure features;
- gradient-boosted trees / regularised models with strict purged walk-forward validation;
- sequence models (LSTM/Transformer) on order-flow streams — only with enough data and a strong validation protocol;
- evolutionary search for simple formulas in time/price/volume/spread features;
- causal-discovery / feature-selection methods with stability selection;
- reinforcement learning for execution timing, not as a first prediction model.

Requirements: purged walk-forward splits, embargo periods, block-bootstrap confidence intervals, deflated Sharpe / probability of backtest overfitting, cost stress, and a separate untouched holdout. Log every trial in the research registry.

---

## 4. Datasets and infrastructure

Our current MT5 data is **bar data** (D1/W1/M15/M5) — too coarse for microstructure. We need to check and probably supplement:

1. **MT5 tick history** — probe with `CopyTicksRange` / a small exporter; demo broker tick history is often shallow (we saw only recent tick files locally). It may not give 3 years.
2. **Dukascopy / TrueFX / HistData** — free historical FX tick bid/ask data; good starting point for EURUSD, GBPUSD, USDJPY.
3. **Binance/Bybit public data** — free L2 order-book snapshots, trades and liquidations for crypto; excellent microstructure laboratory, though market structure differs from FX. Use it to develop/validate methods before porting any hypothesis to FX/futures.
4. **Futures data** — CME via paid vendors (Databento, FirstRate, etc.) or sample data; futures give volume, open interest, tick rules and central auction structure; much better for microstructure than CFD FX if budget allows.
5. **Calendars and structural timestamps** — economic calendar (we already have a snapshot), fixing times, futures roll/expiry dates, central-bank meetings, holidays, DST.

Infrastructure:

- Store tick data in a columnar/embedded DB (DuckDB, Parquet, SQLite for modest sizes) with `symbol, ts_utc, ts_exchange, bid, ask, bid_size, ask_size, trade_price, trade_size, aggressor_side` where available.
- Build event-time bars: tick count bars, volume bars, dollar bars, range bars, 1s/5s/1m bars with order-flow features.
- Build a **cost model** per symbol/session: observed spread distribution, commission, slippage, swap.
- Keep the existing research registry and evaluation gates, but create a new `research/discovery/` track separate from the old strategy specs.
- Separate discovery data from validation data in time; do not tune on the final holdout.

---

## 5. Concrete first experiments (what I would actually run first)

I would start with a focused **2–4 week discovery sprint** on one or two liquid instruments, not seven pairs at once.

### Phase A — data reality check and baseline fact sheet

- Probe MT5 tick depth; export whatever is available.
- If insufficient, download 3 years of EURUSD/GBPUSD tick data from Dukascopy and 1–2 years of BTCUSDT/ETHUSDT L2/trades from Binance for a microstructure lab.
- Build 1s/1m bars and event-time bars.
- Compute baseline distributions: returns, spread, volatility, volume, autocorrelation, variance ratios, Hurst/DFA, intraday seasonality. Compare against shuffled/block-bootstrap nulls.

### Phase B — microstructure tests

- Signed trade autocorrelation and order-flow imbalance predictive tests at 1s–5m.
- Trade arrival clustering (Hawkes-style inter-arrival statistics).
- Spread/volatility/volume seasonality by minute-of-day and around scheduled events.
- Simple baseline model: can OFI + microprice + recent volatility predict next 1–5 minute return after spread? Measure out-of-sample R², hit rate, expectancy in spread units.
- Test whether any signal survives realistic spread/slippage and whether turnover would be feasible.

### Phase C — cross-asset and nonlinear diagnostics

- Lead-lag / transfer entropy between related instruments at accessible horizons.
- Correlation-matrix eigenvalues/PCA stability; regime/change-point detection.
- Nonlinear diagnostics with surrogate data (DFA, permutation entropy, recurrence, embedding dimension).

### Phase D — decide

- Only if a robust, cost-surviving fact emerges: write a pre-registered hypothesis and build a new event-driven prototype.
- If the effects are only sub-second or vanish after costs: document and move on. That is a successful result — it prevents wasted years.

---

## 6. What I would explicitly avoid

- Brute-forcing thousands of indicators or ML black boxes on raw bars and picking the best backtest.
- Starting with “chaos theory” or “the market is controlled by an algorithm” as an assumption rather than a testable hypothesis.
- Deep learning on price alone without order-flow/liquidity features.
- Ignoring execution: a high-frequency statistical edge on EURUSD is worthless if MT5 spread/latency cannot capture it.
- Reusing the old FVG/OB framework with a new name. We can abandon the old strategies; we should keep the **evaluation discipline** (pre-registration, OOS, costs, multiple-testing correction, registry).

---

## 7. My honest expectation

The probability that we find a secret deterministic formula that “cracks the market” the way a mathematical proof cracks primes is low. Markets are adaptive, noisy, adversarial and high-dimensional. But the probability of finding **some measurable, stable statistical structure** — especially in microstructure, intraday seasonality, order flow, cross-asset lead-lag, or volatility/regime dynamics — is much higher, and it is worth investigating properly. Most such structures will either be too small after costs, too fast for retail execution, or decay over time. The point of the program is to find out which, if any, survive.

**Where I would start tomorrow:** build the tick/event-time dataset and run the baseline fact sheet + order-flow tests on EURUSD (or a free crypto L2 lab), while keeping the existing bar data for intraday seasonality checks. That gives us real empirical ground instead of another conceptual framework.

If you want, I can begin by writing the discovery charter and implementing the tick-history probe/export plus the first baseline analysis on the data we already have.

---

## User (2026-12-27 10:57:34 EAT)

> Binance/Bybit public data — free L2 order-book snapshots, trades and liquidations for crypto; excellent microstructure laboratory, though market structure differs from FX. Use it to develop/validate methods before porting any hypothesis to FX/futures.

maybe not use crypto for now? maybe regulated markets work different from unregulated markets so using FX, indicies, futures etc would be better?

> The probability that we find a secret deterministic formula that “cracks the market” the way a mathematical proof cracks primes is low. Markets are adaptive, noisy, adversarial and high-dimensional.

yes i do understand this. but what im trying to get at is, there could be order in the noise, maybe during specific time windows it behaves a certain way before resuming with the noisiness etc. you understand what i mean? we aren't trying to predict every second/minute of a 24 hour day. there could be specific windows where it follows some certain kind of structure that can be derived using math, statistics etc? maybe those windows change depending on the day of the week etc. just something unconventional and out of the box. even if say there's external factors like selling pressure and we see an asset like EU selling. it doesn't just sell at one go, there's pull backs and consolidations and maybe studying that in tick data format could get us somewhere. we also need to find a way to study multi timeframe data. instead of only looking at tick data, we can combine tick data with minute data with hour data with 4hr data etc and see if we get anywhere. if we can even afford we can study continuous data like tick data, 2 ticks data, 3 ticks data, ...1 minute data, 2 minutes data,...11 minutes data..., 1 hour data, 2 hours data, 3 hours data,...7 hours data, ...11 hours data etc. just continuous data. maybe that can get us somewhere. you understand what i mean? just use unconventional ways

Yes, I understand that finding one secret deterministic formula that cracks the entire market is unlikely. I'm not assuming that the market is perfectly predictable.

But what I'm trying to explore is whether **there is order within the apparent randomness, and whether that order emerges under specific conditions or during particular periods.**

For example:

1. **Time-dependent behaviour**

   Perhaps the market behaves differently during particular time windows. There might be periods when price movements exhibit recurring statistical properties, followed by periods that are predominantly noisy. These windows could vary depending on the day of the week, trading session, market conditions, volatility or other variables.

   We don't need to predict every second of a 24-hour trading day. What if we could identify specific windows during which the market exhibits statistically measurable behaviour that we can exploit?

2. **Studying the internal structure of price movements**

   Consider EUR/USD experiencing sustained selling pressure.

   Price doesn't simply move down continuously. It moves through impulses, pullbacks, consolidations and subsequent impulses.

   What if we studied these movements at the tick level to understand their underlying statistical properties?

   For example:
   - What determines the probability of a pullback after a particular downward displacement?
   - Are there recurring relationships between the duration of an impulse, its magnitude and the subsequent retracement?
   - Do consolidations exhibit measurable characteristics before a continuation or reversal?
   - Are these relationships different depending on volatility, time of day or market regime?

   I'm interested in discovering mathematical relationships that might explain or predict these transitions.

3. **Combining multiple temporal resolutions**

   I don't want us to restrict our research to conventional timeframes such as 1-minute, 5-minute, 15-minute, 1-hour and 4-hour charts.

   I'd like us to explore whether combining data across many different temporal resolutions reveals additional information.

   For example:
   - Tick-level data.
   - 2-tick, 3-tick, 5-tick and other tick-based aggregations.
   - 1-minute, 2-minute, 3-minute, 7-minute, 11-minute and other minute-based aggregations.
   - 1-hour, 2-hour, 3-hour, 7-hour, 11-hour and other hourly aggregations.

   Essentially, I'd like us to investigate temporal scales much more broadly instead of assuming that conventional chart intervals are the most meaningful ones.

   We could investigate whether relationships exist between different resolutions. For example, whether patterns at the tick level have any statistical relationship with subsequent movements at the minute or hourly level, or whether combining information from multiple resolutions improves predictive accuracy.

4. **Exploring conditional and recurring structures**

   I want us to investigate whether market behaviour changes depending on combinations of variables such as:
   - Time of day and day of the week.
   - Volatility and trading activity.
   - Direction and magnitude of recent price movements.
   - Duration of impulses and consolidations.
   - Relationships between short-term and long-term price behaviour.

   These are examples, not limitations. I want us to discover relationships rather than impose assumptions about what should work.

**The bigger picture:**

I'm interested in investigating whether financial markets have recurring mathematical and statistical structures that conventional technical analysis doesn't adequately capture.

We should be willing to explore unconventional approaches, but we must remain rigorous. Any discovered relationship needs to be tested against historical data, unseen data and realistic trading costs. We must guard against overfitting and false patterns.

I don't want us to manufacture patterns from random data. I want us to systematically investigate whether genuine, repeatable and exploitable relationships exist.

Think beyond conventional trading strategies. Think about the underlying data, its temporal structure, its statistical properties and the relationships between different scales.

Let's approach this as a serious mathematical and computational research problem.

> If you want, I can begin by writing the discovery charter and implementing the tick-history probe/export plus the first baseline analysis on the data we already have.

yes. how do we get started right away?

---

## OpenCode (2026-12-27 10:57:34 EAT)

I’ll start with the discovery charter, a broker tick-history probe, and the first bar-data baseline study (intraday seasonality and multi-scale statistics). No crypto for now — we’ll stay on regulated FX/markets.

---

## OpenCode (2026-12-27 11:02:57 EAT)

We’ve already started. I set up the discovery track, probed MT5 tick history, and ran the first two baseline experiments on the existing FX data. Here is where we are.

---

## 1. What was created

- `docs/MARKET_DISCOVERY.md` — the discovery charter: question, null hypotheses, research pillars (intraday seasonality, multi-resolution, path shape, microstructure/order flow, cross-asset, nonlinear diagnostics, ML), data tiers and discipline.
- `research/discovery/registry.csv` — separate experiment registry for discovery work (not the old strategy backlog).
- `scripts/research/discovery_baseline.py` — baseline analysis for intraday seasonality and multi-scale statistics.
- `src/mql5/ResearchTickProbe.mq5` + `scripts/run_tick_probe.py` — MT5 tick-history depth probe.
- `research/discovery/2026-12-27-baseline-D1-D2.md` — first results memo.

---

## 2. First result: intraday time structure is real and very stable (D1.1)

Using FX7 M5 data from **2020–2026**:

- Minute-of-day absolute-return profile (288 five-minute NY bins):
  - **Minimum: 1.07 bps at 17:50 NY**
  - **Maximum: 6.12 bps at 08:30 NY**
- Cross-period profile correlations (288 bins):
  - 2020–21 vs 2022–23: **0.936**
  - 2022–23 vs 2024–25: **0.960**
  - 2024–25 vs 2026: **0.958**
  - 2020–21 vs 2024–25: **0.888**
- Every pair shows the same kind of stability (early vs recent profile correlations 0.89–0.96).
- Volume/volatility peaks around 08:00–11:00 NY; lowest activity late in the NY afternoon/early Asia.
- Day-of-week activity rises into Friday (Monday avg abs return 1.96 bps → Friday 2.33 bps), consistent with weekend position squaring.

This confirms your intuition in a measurable way: **the market is not uniformly noisy through time.** There are strongly persistent time windows for volatility, range and volume. That by itself is not directional alpha, but it is a valuable conditioning variable for everything else — cost/execution timing, volatility filters, event studies, impulse/retracement tests and multi-scale analysis.

One anomaly was flagged: hours 17–18 NY show a strange signed-return t-stat (hour 18 mean +0.20 bps, t≈+30; hour 17 −0.08 bps, t≈−10.7). That is almost certainly a **rollover/day-boundary/data artefact**, not a real edge. It is now on the audit list — exactly the kind of thing we must check before believing a pattern.

---

## 3. First result: multi-scale variance scaling is close to Brownian (D2.1)

Using non-overlapping M5→D1 log returns:

| Horizon | Std (bps) | Variance ratio vs 5m |
| ------- | --------: | -------------------: |
| 5m      |      3.39 |                 1.00 |
| 30m     |      8.13 |                 0.96 |
| 1h      |     11.46 |                 0.96 |
| 4h      |     22.86 |                 0.95 |
| 1d      |     54.88 |                 0.91 |

- Hurst-like log-log slope: **0.496** (0.5 = Brownian)
- 5-minute return autocorrelation:
  - lag 1: **−0.020**
  - lag 2: −0.007
  - lags 3+: ≈ 0

Interpretation: at the **5-minute+ scale**, price behaves very close to a random walk, with a tiny short-horizon negative autocorrelation — possibly bid–ask bounce/microstructure, which we cannot separate without tick data. No multi-scale trend/memory edge is visible in M5 bars.

---

## 4. Tick-data availability: MT5 demo history is too shallow (D4.1)

The tick probe found:

- Older windows (2018–2026 quarterly samples) returned **0 ticks**, even after retry/waiting.
- Recent/current-month ticks do exist: e.g. GBPUSD 2026-12-24 12:00–14:00 returned **14,665 ticks**.

So MT5 demo tick history is **recent-only/shallow**, not usable for a 3-year tick study. For microstructure work we need an external tick source:

- **Dukascopy** — free historical FX tick bid/ask data (EURUSD, GBPUSD, USDJPY, etc.).
- Alternatives: TrueFX, HistData.
- Later, for indices/metals/futures, a futures data vendor if budget allows.
- No crypto for now — agreed.

---

## 5. What we do next, in order

### Step 1 — Acquire real FX tick data

Build a downloader/converter for Dukascopy tick files for at least:

- EURUSD, GBPUSD, USDJPY
- 3 years of tick bid/ask data

We need tick-level bid/ask so we can study spread, quote changes, trade direction proxies and event-time aggregations.

### Step 2 — Audit the 17:00–18:00 NY anomaly

Before treating time-of-day findings as signal, inspect raw timestamps, server/NY DST conversion, rollover spread widening and any data gaps around the daily rollover. This is a data-quality gate.

### Step 3 — Build the multi-resolution event-time pipeline

From ticks, construct:

- tick bars (1, 2, 3, 5 ticks…),
- volume/dollar/range bars,
- 1-second and 1-minute bars,
- arbitrary minute bars (1, 2, 3, 5, 7, 11… minutes),
- hourly bars (1, 2, 3, 4, 7, 11… hours).

This directly implements your multi-resolution idea. From M5 bars we can only aggregate to multiples of 5 minutes; ticks/M1 allow us to test the non-standard scales.

### Step 4 — Run the first real microstructure/path-shape experiments

- **D4.2:** trade-sign autocorrelation, order-flow imbalance, quote-change/microprice features, inter-arrival clustering (Hawkes-style stats), spread/volatility interactions.
- **D3.1:** after a normalized impulse of X×ATR or X×spread, what is the distribution of retracement depth and duration? Does it change by session, volatility regime, day-of-week, or order-flow state?
- **D2.1 extended:** repeat variance scaling/autocorrelation on tick and arbitrary minute bars.

### Step 5 — Only then look for a strategy

Any robust fact gets a pre-registered hypothesis, a realistic cost model, and an out-of-sample test before any prototype. We keep the old strategy registry closed and separate.

---

## Bottom line

We have started with the least glamorous but most important layer:

- **Confirmed** strong, stable intraday time/volatility structure.
- **Confirmed** that at 5-minute scales the series is close to Brownian with only tiny short-lag autocorrelation.
- **Confirmed** MT5 demo tick history is insufficient, so the next enabling step is external FX tick data.

If you want me to continue immediately, the next concrete build is the **Dukascopy tick downloader + tick→event-time pipeline**, starting with EURUSD/GBPUSD, then repeating the baseline and running the first order-flow/path-shape tests.

---

## User (2026-12-27 11:47:38 EAT)

okay we can proceed

---

## OpenCode (2026-12-27 11:47:38 EAT)

I’ll build the Dukascopy FX tick downloader next. First I’ll verify the file format on a small sample so we parse ticks correctly before downloading years of data.

---

## OpenCode (2026-12-27 11:55:30 EAT)

We proceeded. Here is what is now in place and what the first data says.

### What was built

- `docs/MARKET_DISCOVERY.md` — discovery charter (research pillars, null-model discipline, data tiers, registry, no crypto, regulated FX first).
- `research/discovery/registry.csv` — experiment registry (D1.1, D2.1, D3.1, D4.1, D4.2, D5.1).
- `scripts/research/discovery_baseline.py` — M5/D1 intraday seasonality and variance-scaling baseline.
- `scripts/research/discovery_multiscale_m1.py` — M1 arbitrary-resolution variance scaling, ACF, minute-of-day profile and rollover audit.
- `src/mql5/ResearchTickProbe.mq5` + `scripts/run_tick_probe.py` — MT5 tick-history depth probe.
- `scripts/research/dukascopy_ticks.py` — Dukascopy FX tick downloader/reader (format verified).
- **M1 data exported for all 7 FX pairs, 2020–2026** (~2.6M bars per pair) under `data/research/bars/m1_bars_*_M1.csv`.
- Discovery notes:
  - `research/discovery/2026-12-27-baseline-D1-D2.md`
  - `research/discovery/2026-12-27-baseline-M1-multiscale.md`

### Finding 1 — Intraday time structure is strong and stable

At minute resolution (1,440 NY bins):

- Average absolute 1-minute return: **min 0.47 bps at 16:42 NY**, **max 4.45 bps at 08:30 NY**.
- Cross-period profile correlations:
  - 2020–21 vs 2022–23: **0.930**
  - 2022–23 vs 2024–25: **0.974**
  - 2024–25 vs 2026: **0.950**
- The same structure appears at 5-minute resolution (correlation 0.89–0.96) and across every pair.

This supports your core intuition: the market is not uniformly noisy through time; volatility, range and activity have highly repeatable intraday windows. It is not directional alpha by itself, but it is a real structural feature to build conditional tests on.

### Finding 2 — Multi-scale variance is very close to Brownian

On 18.1M valid M1 returns:

- Variance ratios from 1m to 11h: **0.939–0.988**
- Hurst-like log-log slope: **0.4988** (0.5 = Brownian)
- 1-minute ACF: lag1 **−0.0146**, lag2 −0.0047, lag3 −0.0040, lags 10/20 ≈ 0
- 5-minute ACF from previous run: lag1 −0.020

Going to arbitrary resolutions (2, 3, 5, 7, 11, 13, 17, 23, 30, 45, 90, 180, 420, 660 minutes) did not reveal hidden trend/memory structure at the bar level. The slight negative short-lag autocorrelation is the only persistent deviation — likely bid–ask bounce/microstructure, which we need tick data to study properly.

### Finding 3 — A rollover artifact caught before it fooled us

The minute-level signed-return audit found:

- **18:00 NY: mean +1.757 bps, t = +61.6** (11,595 samples)
- 17:05 NY: +0.464 bps, t = 19.6
- Raw EURUSD 2024 inspection shows the 18:00 bar is positive on ~75% of days, median +1.118 bps, every weekday.

This is at the broker daily rollover boundary (server 01:00 = NY 18:00) and is almost certainly a **quote/rollover/stale-bar artifact**, not a tradable edge. It is now flagged and should be excluded from baseline statistics unless verified with bid/ask tick data. This is exactly why we audit before building.

### Tick data status

- MT5 demo historical ticks are shallow: 2018–2026 sample windows returned **0 ticks** even after retry; current-month ticks only (e.g., GBPUSD 2026-12-24 returned 14,665 ticks in 2 hours).
- Dukascopy downloader works on a sample (LZMA bi5 → 4,214 ticks for EURUSD 2024-01-15 12:00 UTC; format parsed correctly).
- A concurrent download test hit **HTTP 429 rate limiting** after ~14 files, so we need polite pacing/backoff or an alternative source (TrueFX/HistData/futures vendor) rather than aggressive parallel downloads.

### What I would do next

1. **Run D3.1 now on M1 data** — impulse/retracement conditional statistics: after a displacement of X × volatility over N minutes, what is the distribution of retracement depth/duration, split by session, volatility percentile and weekday? This directly tests your “impulse → pullback → consolidation” idea and does not need ticks.
2. **Build a polite tick downloader** — sequential/limited workers with backoff for Dukascopy, or evaluate TrueFX/HistData; then build tick → event-time bars (1/2/3/5/… tick bars, 1s, arbitrary minute bars) and run D4.2 order-flow/microstructure tests.
3. **Audit the 18:00 rollover artifact with bid/ask ticks** before anything uses that time-of-day result.

The old strategy backlog stays closed; this discovery program is now running on its own track.

---

## User (2026-12-27 12:02:12 EAT)

yes, we can continue

---

## OpenCode (2026-12-27 12:11:56 EAT)

We ran the next discovery experiment — **D3.1 impulse → retracement/path behaviour** — on the full FX7 M1 dataset (2020–2026, 18M one-minute returns). It found a real, stable conditional structure, but not yet a trading edge.

### Experiment setup

- Impulse: 15-minute return normalized by prior 60-minute volatility:
  `z = r_15m / (sigma_1m × √15)`
- Events: `|z| ≥ 2.0`
- After the impulse, observe the next **60 minutes** (non-overlapping windows; 17:00–18:59 NY rollover excluded).
- Metrics measured in units of impulse size `D`:
  - max retracement against the impulse
  - max continuation beyond the impulse
  - final 60-minute move
  - hit rates for 25/50/75/100% retracement
  - median time to 50% retracement

### What it found

**105,529 impulse events** across the 7 pairs.

| Group                |       n | Median max retracement | Median extension | Hit 50% retrace | Hit 75% retrace | Median time to 50% | Mean final move |
| -------------------- | ------: | ---------------------: | ---------------: | --------------: | --------------: | -----------------: | --------------: | ---------- | ------------ |
| Strong impulses (`   |       z |                   ≥2`) |          105,529 |     **0.703 D** |         0.671 D |          **63.4%** |           47.2% | **30 min** | **−0.011 D** |
| Random-time baseline | 248,577 |                1.923 D |          1.914 D |           83.6% |           76.0% |              5 min |        −0.022 D |

The baseline retraces more because its “impulse” `D` is usually small relative to a 60-minute path; the meaningful result is the event behaviour:

- After a strong 15-minute impulse, price typically pulls back about **70% of the impulse**.
- It reaches **50% retracement 63% of the time** within an hour; 75% retracement 47%; full retracement 34%.
- Median time to 50% retracement: **30 minutes**.
- Average 60-minute net move after the impulse: essentially **zero** — no directional continuation edge on average.

### Where it changes

**By impulse strength:**
| z bucket | n | median retracement | hit 50% | hit 75% |
|---|---:|---:|---:|---:|
| 2–2.5 | 88,464 | 0.714 D | 64.0% | 47.9% |
| 2.5–3 | 12,298 | 0.670 D | 61.2% | 45.0% |
| 3+ | 4,767 | 0.593 D | 56.6% | 39.3% |

Stronger impulses (3σ+) retrace **less** — they are more continuation-like, though still no net drift at 60m.

**By session:**
| Session | n | median retracement | hit 50% | median t50 |
|---|---:|---:|---:|---:|
| Pre-London | 6,762 | 0.947 D | **72.7%** | 21m |
| Asia | 24,009 | 0.722 D | 64.7% | 26m |
| London | 19,168 | 0.716 D | 63.5% | 30m |
| NY | 25,818 | 0.755 D | 65.2% | 27m |
| Lunch | 9,621 | 0.644 D | 60.5% | 36m |
| Afternoon | 13,376 | 0.619 D | 58.8% | 37m |
| Late-London | 6,775 | 0.557 D | **54.6%** | 45m |

- Pre-London impulses retrace most strongly.
- Late-London/afternoon impulses retrace least — closer to continuation behaviour, but still no net directional drift by 60m.

**Stability:**

- By period (2020–21 / 2022–23 / 2024–25 / 2026): median retracement `0.692 / 0.702 / 0.708 / 0.714`; hit50 `63.0% / 63.1% / 63.7% / 64.0%`; t50 `30 / 30 / 29 / 28 min`.
- By pair: median retracement `0.688–0.722`; hit50 `62.4–64.2%`.
- Up and down impulses almost identical.

### What this means

There is a **real, repeatable conditional property**: strong 15-minute impulses tend to be partially retraced over the next hour, with very stable behavior across six years, seven pairs and both directions. That is exactly the kind of “order within the noise” you were asking about.

But it is **not an edge yet**:

- no entry/stop rule,
- no spread/slippage/commission,
- no check whether a fade trade targeting the 50–75% retracement has positive expectancy after costs,
- no test of the max-extension tail / stop placement.

### Next experiments

1. **D3.1b — turn this into an explicit testable rule family**
   Example: after a 15m ≥2σ impulse, enter a fade toward 50% or 75% retracement, stop beyond 1× impulse extension or ATR/ADR distance, fixed time exit at 60m. Test net of realistic costs, by session and z bucket, on dev/val/holdout. This will tell us whether the statistical retracement survives as a tradable edge.
2. **D3.1c — multi-resolution path efficiency**
   Does the retracement probability change when the impulse is a clean one-sided move versus choppy? Add path-efficiency measures using 1m highs/lows.
3. **D4.2 — tick microstructure** remains blocked on external tick data: MT5 historical ticks are shallow and Dukascopy concurrency hit HTTP 429. Need a paced/backoff downloader or alternative source (TrueFX/HistData).

Files updated:

- `scripts/research/discovery_path_shape.py`
- `research/discovery/2026-12-27-D3.1-path-shape.md`
- `research/discovery/registry.csv`
- `docs/MARKET_DISCOVERY.md`

Local output: `data/research/discovery_path_k15_H60_z2.0/`.

---

## User (2026-12-27 12:27:51 EAT)

okay, we can continue to the next step

---

## OpenCode (2026-12-27 12:27:51 EAT)

I’ll turn the impulse→retracement finding into an explicit, cost-aware test: fade vs continuation after the 15-minute 2σ impulse, with defined stop/target distances and a 60-minute time exit.

---

## OpenCode (2026-12-27 12:29:39 EAT)

We ran the next step — **D3.1b: turning the impulse→retracement fact into an explicit, cost-aware rule family** — and it failed after costs.

### What was tested

Using the same 15-minute `|z| ≥ 2` impulses (105,528 events across FX7 M1, 2020–2026):

- Entry: next M1 open after the impulse
- Modes:
  - **Fade** — trade against the impulse
  - **Continuation** — trade with the impulse
- Targets: **0.5D** or **0.75D** (D = impulse size)
- Stops: **0.5D** or **1.0D** beyond the impulse endpoint
- Exit: TP/SL or **60-minute time exit**
- If TP and SL are both touched in the same M1 bar, SL is assumed first (conservative)
- Costs: **1.0 pip spread + 0.2 pip slippage** round trip; 2× cost stress included

### Results — all 8 variants negative

| Mode         | Target | Stop |       n |  Win% | Gross R |      Net R | Net 2× R |      t |
| ------------ | -----: | ---: | ------: | ----: | ------: | ---------: | -------: | -----: |
| Fade         |   0.5D | 0.5D | 105,525 | 50.2% |  +0.020 | **−0.296** |   −0.612 |  −96.0 |
| Fade         |   0.5D | 1.0D | 105,528 | 61.9% |  +0.009 | **−0.149** |   −0.307 |  −73.0 |
| Fade         |  0.75D | 0.5D | 105,525 | 41.0% |  +0.023 | **−0.293** |   −0.609 |  −79.8 |
| Fade         |  0.75D | 1.0D | 105,528 | 52.3% |  +0.010 | **−0.148** |   −0.306 |  −62.2 |
| Continuation |   0.5D | 0.5D | 105,525 | 47.9% |  −0.022 | **−0.340** |   −0.657 | −109.7 |
| Continuation |   0.5D | 1.0D | 105,528 | 59.5% |  −0.015 | **−0.173** |   −0.331 |  −84.3 |
| Continuation |  0.75D | 0.5D | 105,525 | 38.9% |  −0.023 | **−0.341** |   −0.658 |  −92.9 |
| Continuation |  0.75D | 1.0D | 105,528 | 50.2% |  −0.015 | **−0.173** |   −0.331 |  −72.7 |

### Interpretation

- The D3.1 pullback structure is **real**, but **the average gross edge is essentially zero**: fade gross `+0.009R` to `+0.023R`; continuation slightly negative.
- The cost drag is roughly **0.15R per trade** because the impulse-sized stops are only about **6–8 pips**; the 1.2-pip round-trip cost is huge relative to the available move.
- No period (2020–21, 2022–23, 2024–25, 2026) turns the result positive; 2× cost stress makes it much worse.
- This is a clean negative result: **the statistical retracement property does not survive as a tradable rule under this cost/stop geometry.**

### Files updated

- `scripts/research/discovery_impulse_strategy.py`
- `research/discovery/2026-12-27-D3.1b-impulse-strategy.md`
- `research/discovery/registry.csv` — D3.1b marked `completed / reject_rule_family`
- `docs/MARKET_DISCOVERY.md`
- Local output: `data/research/discovery_impulse_strategy_k15_H60_z2.0/`

### Next

I would **not** keep tuning this impulse-retracement rule family — the gross edge is too close to zero and costs dominate. The next real step is **D4.2 microstructure**, which needs external tick/quote data; the Dukascopy downloader is built but must be changed to polite pacing/backoff (the concurrent attempt hit HTTP 429) or switched to another tick source. Until then, further bar-level path-shape variants are lower priority than getting bid/ask tick data.

---

## User (2026-12-27 14:08:58 EAT)

Did Pre-London alone have a positive Gross R in `discovery_impulse_strategy.py`?

---

## OpenCode (2026-12-27 14:09:10 EAT)

Yes — **Pre-London Fade had positive gross R**, but it was not the only session with positive gross, and **no variant was positive after costs**.

### Pre-London fade variants

| Mode | Target | Stop |     n |    Gross R |  Net R |
| ---- | -----: | ---: | ----: | ---------: | -----: |
| fade |   0.5D | 0.5D | 6,762 | **+0.035** | −0.411 |
| fade |   0.5D | 1.0D | 6,762 | **+0.019** | −0.204 |
| fade |  0.75D | 0.5D | 6,762 | **+0.049** | −0.396 |
| fade |  0.75D | 1.0D | 6,762 | **+0.021** | −0.202 |

- Pooled Pre-London fade: gross **+0.031R**, net **−0.303R**.
- Pre-London **continuation** was negative gross (`−0.030R` to `−0.041R`).

### Was Pre-London alone positive on gross?

No. For example, the fade `target=0.5D / stop=1.0D` variant by session:

| Session     |      n | Gross R |  Net R |
| ----------- | -----: | ------: | -----: |
| Asia        | 24,009 |  +0.009 | −0.198 |
| Pre-London  |  6,762 |  +0.019 | −0.204 |
| London      | 19,168 |  −0.006 | −0.148 |
| Lunch       |  9,621 |  +0.025 | −0.113 |
| NY          | 25,817 |  +0.006 | −0.112 |
| Late-London |  6,775 |  +0.032 | −0.080 |
| Afternoon   | 13,376 |  +0.007 | −0.165 |

So Pre-London was one of several sessions with slightly positive gross; Late-London and Lunch were actually higher in gross, and **all sessions remained strongly negative net** because the stop distances were too small relative to the 1.2-pip cost assumptions.

---

## User (2026-12-27 14:10:25 EAT)

> I would not keep tuning this impulse-retracement rule family — the gross edge is too close to zero and costs dominate. The next real step is D4.2 microstructure, which needs external tick/quote data; the Dukascopy downloader is built but must be changed to polite pacing/backoff (the concurrent attempt hit HTTP 429) or switched to another tick source. Until then, further bar-level path-shape variants are lower priority than getting bid/ask tick data.

okay cool. we can proceed with this

---

## OpenCode (2026-12-27 14:10:25 EAT)

I’ll fix the tick downloader to be polite/backoff-aware and test whether the Dukascopy rate limit has cleared; if it has, I’ll start a small resumable tick sample and build the event-time pipeline on it.

---

## OpenCode (2026-12-27 14:14:41 EAT)

We proceeded with the tick-data step. Here is where the microstructure pipeline stands.

### Dukascopy downloader

- Reworked `scripts/research/dukascopy_ticks.py` to be polite:
  - rate limiter (`--min-interval`)
  - fewer workers (2)
  - HTTP 429 exponential backoff
  - cached/resumable raw `.bi5` files
  - date/hour skipping for market-closed hours
- Format verified: `.bi5` LZMA → 20-byte records `>3I2f` (ms offset, ask, bid, ask_vol, bid_vol), prices scaled 1e5 for EURUSD/GBPUSD, 1e3 for JPY pairs.

### Tick sample obtained

Dukascopy still throttles after a burst — with 2 workers/0.25s it fetched **23 of 24 hours** before a 429; one hour missing. Current sample:

- **EURUSD, 2025-01-02**
- **102,410 ticks**, ~487 KB compressed
- Median spread **0.30 pips**, p90 **0.40**, max 5.20 (rollover at NY 17:00–18:00 has median ~2.0 pips)
- Median inter-arrival **157 ms**, mean 808 ms, p90 1.93 s

For multi-year data we still need a slow scheduled/resumable downloader or alternative tick source (TrueFX/HistData/futures vendor), because Dukascopy’s rate limit makes bulk downloading a background job, not an interactive one.

### First microstructure baseline (D4.2 prototype)

Script: `scripts/research/discovery_tick_microstructure.py`
Output: `data/research/discovery_tick_sample/report.md`

Preliminary findings on this one-day sample:

- **Tick return ACF:** lag1 **+0.2147**, lag2 +0.1037, lag5 +0.0013, lag10 −0.0056
- **Quote-direction sign ACF:** lag1 +0.0902, lag2 +0.1258
- **N-tick bar variance ratio vs 1-tick:**  
  2 ticks 1.226 · 5 ticks 1.494 · 10 ticks 1.633 · 50 ticks 1.724 · 100 ticks 1.880
- **1-second bars:** 24,054 returns, std 0.331 bps, ACF1 +0.0148, ACF5 +0.0338
- **1-minute bars:** 1,376 returns, std 1.828 bps, ACF1 +0.0476

Interpretation: at tick/quote level, changes are positively autocorrelated and variance grows faster than √N in tick time — consistent with quote-update persistence / order-flow clustering. That is a real microstructure phenomenon worth studying, but this is **one day of quote ticks from one pair**; it is not yet evidence of a tradeable edge. Dukascopy “volume” fields are quote volumes, not actual executed trade sizes, and we have no L2 depth.

### Current status / next step

- Pipeline works end-to-end: raw bi5 → tick iterator → tick/1s/1m and N-tick bars → ACF/variance-ratio report.
- The bottleneck is now **tick data depth**, not code.
- Next options:
  1. Run a slow background/resumable Dukascopy download for EURUSD + GBPUSD (e.g., 1–3 months first) with strict pacing and backoff; or
  2. Evaluate TrueFX/HistData or a futures vendor for multi-year tick data.
- Once we have a multi-week/multi-month sample, the first genuine D4.2 tests are:
  - does tick ACF / N-tick variance ratio persist across days, sessions and spread regimes?
  - is there a spread-adjusted predictive relation from quote/microprice imbalance?
  - can any microstructure rule beat the realistic 0.3–0.6 pip spread + commission?

Update files: `research/discovery/2026-12-27-D4.2-tick-pipeline.md`, `research/discovery/registry.csv`, `docs/MARKET_DISCOVERY.md`.

---

## User (2026-12-27 14:19:00 EAT)

cool, we can proceed with the next step

---

## OpenCode (2026-12-27 14:19:00 EAT)

I’ll check how many days of tick data we can assemble locally (MT5 recent ticks) and test a small paced Dukascopy multi-day download before running the persistence tests.

---

## OpenCode (2026-12-27 14:25:52 EAT)

We proceeded with the tick step — built an MT5 tick exporter, exported 12 days of EURUSD/GBPUSD ticks, and ran a multi-day persistence check. The result is a **data-quality warning, not an edge**.

### What was done

- Added `src/mql5/ResearchTickExport.mq5` + `scripts/export_mt5_ticks.py` to export broker ticks to CSV.
- Exported **EURUSD and GBPUSD, 2026-10-05..2026-10-16** (12 NY days):
  - EURUSD: 82.5 MB
  - GBPUSD: 143.7 MB
- Added `scripts/research/discovery_tick_persistence.py` to compute per-day tick statistics, ACF, sign ACF, N-tick variance ratios and 1s/1m ACF.

### Multi-day MT5 tick results

| Metric        | EURUSD mean | GBPUSD mean |
| ------------- | ----------: | ----------: |
| Median spread |  ~0.00 pips |  ~0.10 pips |
| Tick mid ACF1 |  **−0.200** |  **−0.261** |
| Tick mid ACF2 |      +0.037 |      +0.049 |
| Sign ACF1     |  **−0.288** |  **−0.313** |
| VR10          |       0.650 |       0.559 |
| VR50          |       0.585 |       0.485 |
| VR100         |       0.589 |       0.468 |
| 1s ACF1       |      −0.088 |      −0.076 |
| 1m ACF1       |      +0.016 |      −0.052 |

All 12 days show negative tick ACF1, negative sign ACF1 and VR < 1 for both pairs. Taken alone that looks like strong tick-level mean reversion.

### But the data itself is suspect

The MT5 demo tick feed looks synthetic or broker-specific:

- **EURUSD median spread ~0.00 pips**; ~84% of rows have `bid == ask`.
- Most rows have `flags = 134` with identical bid/ask.
- It completely contradicts the Dukascopy EURUSD sample from the previous step:
  - Dukascopy: median spread **0.30 pips**, tick ACF1 **+0.215**, sign ACF1 **+0.09**, N-tick VR **>1.2–1.9**
  - MT5 demo: median spread **~0.00**, tick ACF1 **−0.20**, sign ACF1 **−0.29**, VR **<1**

Same market, same idea, opposite sign depending on data source. That is a **data-quality/semantics red flag**, not a discovery. MT5 demo historical ticks are not trustworthy for microstructure research; they are probably reconstructed from bars or generated with missing spread/quote mechanics.

### Conclusion

- Do **not** build any microstructure strategy from these tick samples.
- D4.2 is now **blocked on data quality**, not code.
- Dukascopy one-day sample is too short to judge persistence; MT5 12-day sample is large enough but the feed is suspicious.

### Next step

Acquire a **real multi-week/multi-month FX quote dataset** from a proper feed:

1. **Dukascopy slow/resumable background download** — strict pacing, backoff, no concurrency bursts; e.g. 1–3 months EURUSD/GBPUSD first.
2. Or a regulated alternative: TrueFX (registered), HistData (M1 only, not ticks), or a paid futures/FX vendor.
3. Then re-run the persistence analysis with quality gates:
   - bid/ask spread distribution and zero-spread fraction;
   - tick flags/quote-update semantics;
   - cross-check against M1 bars;
   - persistence across days/sessions before any order-flow/rule test.

Updated files:

- `research/discovery/2026-12-27-D4.2-tick-persistence.md`
- `research/discovery/registry.csv` — D4.2 marked `blocked_data_quality`
- `docs/MARKET_DISCOVERY.md`

---

## User (2026-12-27 14:32:35 EAT)

cool, we can proceed with the next step

---

## OpenCode (2026-12-27 14:32:35 EAT)

I’ll test a slower, single-worker Dukascopy download (3s pacing) for one more trading day; if that stays within the rate limit, I’ll scale to a multi-day sample and run persistence.

---

## OpenCode (2026-12-27 14:37:05 EAT)

HistData provides monthly tick zips with a simpler direct download than Dukascopy. I’ll test one month of EURUSD tick data and verify the format.

---

## OpenCode (2026-12-27 14:37:17 EAT)

Dukascopy’s rate limit is too aggressive for bulk work here, so I’m switching the tick acquisition to HistData’s free monthly tick zips (EURUSD/GBPUSD, Sep–Nov 2025) and will run the multi-day persistence tests on that.

---

## OpenCode (2026-12-27 14:39:28 EAT)

We proceeded with the tick data step and got a clear answer: **the tick-level microstructure effect is real and persistent, but too small to trade at retail bid/ask costs.**

### Data acquisition switch

Dukascopy’s endpoint kept hitting HTTP 429 even with polite pacing. I switched to **HistData free monthly tick zips**, which downloaded without issue:

- EURUSD and GBPUSD
- **2025-09, 2025-10, 2025-11**
- ~9.4M ticks total, **78 NY days per pair**
- Realistic spreads: EURUSD median **0.40 pips**, GBPUSD **0.70 pips**

This also clarified the earlier confusion: **MT5 demo ticks are suspect** (84% zero-spread, tick ACF −0.20 to −0.26); HistData confirms a modest positive tick effect.

### Multi-day persistence (HistData)

| Metric        | EURUSD mean | % days > 0 | GBPUSD mean | % days > 0 |
| ------------- | ----------: | ---------: | ----------: | ---------: |
| Tick mid ACF1 |  **+0.103** |  **92.3%** |  **+0.045** |  **82.1%** |
| Tick mid ACF2 |      +0.038 |      94.9% |      +0.043 |      93.6% |
| Sign ACF1     |      +0.059 |      92.3% |      −0.009 |      51.3% |
| VR10          |   **1.255** |   **100%** |   **1.140** |   **100%** |
| VR50          |       1.282 |       100% |       1.162 |       100% |
| VR100         |       1.273 |       100% |       1.154 |       100% |
| 1s ACF1       |     +0.0086 |      71.8% |     −0.0005 |      73.1% |
| 1m ACF1       |     −0.0108 |      50.0% |     −0.0123 |      43.6% |

- Positive tick ACF and variance ratios > 1 persist across all three months and both pairs.
- The effect is concentrated at **tick/quote scale**; on 1-minute bars it disappears.

### Is it tradable? Spread-adjusted test (D4.2b)

At sampled ticks (every 50 ticks), signal = sign of previous 10-tick mid return; forward horizons 10/50/100 ticks; cost = one full spread.

| Symbol | H ticks |      n | Gross bps |    t | Spread bps | Net bps |
| ------ | ------: | -----: | --------: | ---: | ---------: | ------: |
| EURUSD |      10 | 79,903 |   +0.0052 | 3.20 |      0.384 |  −0.379 |
| EURUSD |      50 | 79,903 |   +0.0048 | 1.31 |      0.384 |  −0.379 |
| EURUSD |     100 | 79,903 |   +0.0066 | 1.29 |      0.384 |  −0.378 |
| GBPUSD |      10 | 97,416 |   +0.0070 | 4.86 |      0.587 |  −0.580 |
| GBPUSD |      50 | 97,416 |   +0.0088 | 2.65 |      0.587 |  −0.578 |
| GBPUSD |     100 | 97,416 |   +0.0077 | 1.62 |      0.587 |  −0.580 |

- Gross tick edge: **0.005–0.009 bps** — only **1–2% of the spread**.
- Net after one spread: **−0.38 to −0.58 bps** per trade.
- Statistically detectable, economically irrelevant for a retail taker. This is a market-maker / HFT-inside-spread effect, not something MT5 retail execution can capture.

### Decision

- **D4.2 tick momentum: rejected as retail-tradable**; archived.
- HistData tick pipeline kept for other microstructure questions (scheduled windows, cross-quote lead-lag, event volatility), but not tick-sign momentum.

### Files / scripts

- `scripts/research/histdata_ticks.py` — monthly HistData tick downloader/parser
- `scripts/research/discovery_tick_histdata.py` — daily persistence stats
- `scripts/research/discovery_tick_predictability.py` — spread-adjusted gross/net test
- `research/discovery/2026-12-27-D4.2-histdata-ticks.md`
- `research/discovery/registry.csv` — D4.2 marked `completed_not_tradable`
- `docs/MARKET_DISCOVERY.md`

### Next

The microstructure route now has a clear boundary: tick-scale quote effects exist but are too small after spread. The next discovery priorities are:

1. **D1/D2 time-window and multi-scale effects** — we already found very stable intraday volatility seasonality; test whether conditional strategies or volatility/execution timing can exploit it in a way that survives costs.
2. **D3 path-shape with better geometry** — only if a different entry/stop/holding formulation can produce gross > spread/range; the simple 15m impulse fade has already failed.
3. **D5 cross-asset lead-lag / relative structure** — test at horizons accessible on M1/M5, not tick-only.

---

## User (2026-12-27 14:50:42 EAT)

cool, we can proceed with the next step

---

## OpenCode (2026-12-27 14:50:42 EAT)

Next I’ll run the cross-asset discovery test (D5.1): lead-lag relationships among the 7 FX pairs at 15-minute resolution, with split-half stability checks and common-factor residualization.

---

## OpenCode (2026-12-27 14:55:13 EAT)

We ran the next discovery step — **D5.1 cross-asset lead-lag / factor structure** on the 7 FX pairs at M15 (2020–2026, 171,467 aligned returns). Result: **no useful cross-asset lead-lag edge**, only the expected strong common USD factor.

### What was tested

- Aligned M15 log returns for all 7 pairs.
- Ordered pair lead-lag correlations:
  `corr(ret_follower[t], ret_leader[t-lag])` for lags 1,2,3,4,6,8,12 bars (15m–3h).
- Required same NY day and exact contiguous time gap.
- Split into **dev 2020–2023** and **val 2024–2026**; a signal only counts if same sign and `|corr| > 0.01` in both halves.
- Repeated after removing the common FX7 mean factor (residual lead-lag).
- Also computed the same-time correlation matrix and top eigenvalue.

One bug was caught before recording: the first run used column index 6 (tick volume) instead of close. I corrected it to close and reran; numbers below are from the corrected run.

### Results

**Same-time structure**

- Average pairwise correlation: dev **−0.048**, val **−0.029** (negative because USD-base vs USD-quote pairs express opposite USD exposure).
- Top correlation-matrix eigenvalue: dev **4.33**, val **4.45** (n=7) — strong common currency/USD factor, as expected.

**Lead-lag scan**

- Raw stable cells (same sign, `|corr| > 0.01` in dev and val): **0 / 294**.
- Residual cells after removing common factor: **10 / 294**, all tiny (`|corr|` ≈ 0.010–0.025 in each half, max 0.0245). That is consistent with multiple-testing noise across 294 cells; nothing economically meaningful or large enough to matter after spread.

**Conclusion:** no useful cross-asset lead-lag structure at M15 across FX7 beyond the common factor. Higher-frequency cross-quote lead-lag would likely be in the same bid/ask microsecond domain we already ruled out as non-retail-tradable in D4.2.

### Files updated

- `scripts/research/discovery_cross_asset.py`
- `research/discovery/2026-12-27-D5.1-cross-asset.md`
- `research/discovery/registry.csv` — D5.1 marked `completed_no_signal`
- `docs/MARKET_DISCOVERY.md`

### Where that leaves the discovery programme

Completed so far:

| Experiment                             | Result                                                                     |
| -------------------------------------- | -------------------------------------------------------------------------- |
| D1.1 Intraday seasonality              | Strong, stable volatility/volume seasonality; not directional alpha        |
| D2.1 Multi-resolution                  | Variance scaling ≈ Brownian (Hurst .499); tiny 1m/5m negative ACF          |
| D3.1 Impulse→path                      | Strong stable partial-retracement fact                                     |
| D3.1b Explicit fade/continuation rules | All 8 variants negative after costs                                        |
| D4.1/D4.2 Tick microstructure          | Real tick persistence, but gross edge 1–2% of spread → not retail tradable |
| D5.1 Cross-asset lead-lag              | No stable lead-lag edge                                                    |

The remaining plausible discovery directions are:

1. **D3.1c path-efficiency conditioning** — only if clean vs choppy impulses materially change the payoff geometry; otherwise this family is closed.
2. **Different asset classes** — indices/metals/futures (US30, US500, XAUUSD, etc.) where cost-to-range ratios differ.
3. **Time-of-day conditional execution/volatility strategy** — using the strong D1.1 seasonality for volatility timing or execution rather than directional prediction.

We have been thorough on FX microstructure/path/lead-lag; the next high-value move is probably **expanding the discovery lab to indices/metals** rather than further mining FX M15/M1 for weak effects.

---

## User (2026-12-27 15:16:49 EAT)

let's try these two:

1. D3.1c path-efficiency conditioning — only if clean vs choppy impulses materially change the payoff geometry; otherwise this family is closed.

and

3. Time-of-day conditional execution/volatility strategy — using the strong D1.1 seasonality for volatility timing or execution rather than directional prediction.

---

## OpenCode (2026-12-27 15:16:49 EAT)

I’ll run both experiments: first path-efficiency conditioning on the impulse events, then the time-of-day volatility/execution study.

---

## OpenCode (2026-12-27 15:18:58 EAT)

Path-efficiency conditioning ran — now I’ll run the time-of-day volatility/execution study.

---

## OpenCode (2026-12-27 15:21:14 EAT)

Both experiments are done. Here is what they showed.

## 1. D3.1c — Path-efficiency conditioning

**Question:** Do clean impulses behave differently from choppy impulses enough to create a cost-surviving edge?

Using 105,529 15-minute `|z| ≥ 2` impulse events on FX7 M1:

- Efficiency ratio `ER = |close_i − close[i−15]| / sum(|1-minute close changes|)`
- Dev ER quartile cuts: **0.509 / 0.596 / 0.691**

| ER quartile |      n | ER median | Median retracement | Hit 50% retrace | Fade gross R | Fade net R | Continuation gross R |
| ----------- | -----: | --------: | -----------------: | --------------: | -----------: | ---------: | -------------------: |
| Q1 choppy   | 25,940 |      0.44 |        **0.839 D** |       **69.1%** |       +0.010 |     −0.169 |               −0.019 |
| Q2          | 26,438 |      0.55 |            0.724 D |           64.4% |       +0.009 |     −0.150 |               −0.014 |
| Q3          | 26,705 |      0.65 |            0.676 D |           62.0% |       +0.014 |     −0.136 |               −0.018 |
| Q4 clean    | 26,446 |      0.75 |        **0.607 D** |       **58.0%** |       +0.004 |     −0.141 |               −0.008 |

- Choppy impulses do retrace more and clean impulses retrace less — monotonic, stable across every period (2020-21, 2022-23, 2024-25, 2026).
- ER vs max-retracement correlation: **−0.134**; ER vs hit50: **−0.089**.
- **But the payoff geometry barely changes:** fade gross R only `+0.004` to `+0.014R` across quartiles; after 1.2-pip costs every quartile is strongly negative (`−0.136` to `−0.169R`).

**Decision:** path-efficiency conditioning changes the shape of the retracement distribution, not the tradability. **The impulse/path family is now closed.**

## 2. D1.2 — Time-of-day volatility timing and execution

Data: FX7 M5 2020–2026, 288 five-minute NY bins; dev 2020–2023, val 2024–2025, holdout 2026.

### Seasonality forecast out of sample

- 288-bin abs-return profile correlation: **dev vs val 0.946**, **dev vs holdout 0.933**.
- MAE of dev-profile forecast vs constant:
  - val: **0.380 vs 0.620 bps** (~39% lower)
  - holdout: **0.582 vs 0.689 bps** (~16% lower)
- Dev profile min/max: **1.07 / 6.21 bps per 5m** — a 5.8× range.
- Cost-to-expected-move ratio:
  - quiet bins **0.85×** cost (below cost)
  - peak bins **4.94×** cost
  - 96.5% of bins have expected absolute 5m move above the ~1.26 bps cost estimate.
- Hourly ratio to cost: lowest ~1.1× at 00:00/16:00 NY, peak **3.2× at 10:00 NY**; strongest blocks London 02–05 and NY 08–11.

### Directional rule test with time-of-day conditioning

Rule: every 3rd M5 bar (non-overlapping), prior 15m return sign predicts next 15m return; net of 1.2-pip cost; high/low buckets from the dev profile.

| Mode     | Bucket | Period  |       n | Gross bps | Net bps |     t |
| -------- | ------ | ------- | ------: | --------: | ------: | ----: |
| fade     | high   | val     |  86,904 |    +0.090 |  −1.167 |  3.79 |
| fade     | high   | holdout |  42,516 |    +0.107 |  −1.151 |  3.71 |
| fade     | all    | val     | 339,056 |    +0.063 |  −1.194 |  6.94 |
| momentum | high   | val     |  86,904 |    −0.090 |  −1.346 | −3.79 |

- Time-of-day high-vol windows do not produce a cost-surviving directional edge.
- Gross fade edge in high-vol windows is only **~0.09–0.11 bps** vs **~1.26 bps cost**; net is around −1.15 to −1.35 bps.

**Decision:** time-of-day seasonality is a **real, strongly forecastable volatility/activity structure** and should be kept as an execution/risk/volatility-timing feature — choose high-activity windows, size stops/positions by expected range, avoid low-activity periods — but it is **not standalone directional alpha**.

### Files updated

- D3.1c:
  - `scripts/research/discovery_path_efficiency.py`
  - `research/discovery/2026-12-27-D3.1c-path-efficiency.md`
  - registry: D3.1c marked `completed_family_closed`
- D1.2:
  - `scripts/research/discovery_time_volatility.py`
  - `research/discovery/2026-12-27-D1.2-time-volatility.md`
  - registry: D1.2 marked `completed_execution_feature`
- `docs/MARKET_DISCOVERY.md` updated.

### Where we stand

Within FX time/price-only discovery, the major hypotheses have now been tested:

- Strong **intraday volatility seasonality** — real, forecastable, useful as a conditioning/execution feature.
- **Directional time-of-day rules** — no edge after costs.
- **Impulse retracement/path structure** — real distributional structure, no cost-surviving strategy; closed.
- **Tick microstructure** — real tick persistence, too small vs spread; not retail tradable.
- **Cross-asset lead-lag** — no stable edge beyond common factor.
- **Multi-scale variance scaling** — close to Brownian; tiny short-lag autocorrelation.

The most promising next expansion is **moving the discovery lab to indices/metals/futures**, where cost-to-range ratios and market structure differ materially from FX, or testing whether the time-of-day volatility feature improves any new, genuinely positive gross signal.

---
