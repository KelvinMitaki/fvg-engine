# Futures data acquisition & audit for Option B (NQ / GC / ES)

Date: 2026-12-27
Status: **data acquired — partial coverage; futures confirmatory protocol not yet
pre-registered** (see `research/futures/registry.csv`, FUT-1)
Frozen PV-1b lockbox files untouched (manifest still verifies 58/0 mismatch).

## 1. Source and provenance

Source: public Hugging Face dataset **`syncster-data/historical-market-data`**
(futures continuous 1m config; revision/commit
`eff0dac55d843b3b83caec819efa213021a3e3e5`). License/card: `other`, research/
education as-is, no guarantee of accuracy; vendor-derived continuous futures
series, not exchange official files. Raw parquet and converted CSV are local
under `data/research/futures_hf/`; SHA256 manifest:
`research/futures/data_manifest.csv`.

Files:
- `raw/{NQ,ES,GC,SI}.parquet`: 1-minute continuous futures OHLCV, UTC `ts`
  (`timestamp[us, UTC]`), columns `ts,symbol,open,high,low,close,volume`.
- `csv/{NQ,ES,GC}_1m.csv.gz`: converted stdlib-readable CSV
  (`ts_utc` epoch seconds + OHLCV). Conversion used a temporary Python 3.12
  venv with pyarrow 27.0.0; project research scripts remain stdlib-only.
- `tick_sample/`: NQ day 2026-10-05 and GC 2026-07-19..07-30 parquet samples
  (`ts,symbol,price,volume,ask`; no `bid` column, not full bid/ask NBBO).

## 2. Coverage and quality audit

| Symbol | 1m rows | Start (UTC) | End (UTC) | Converted CSV | Notes |
|---|---:|---|---|---|---|
| **NQ** | 3,622,049 | 2016-05-29 22:01 | 2026-10-20 23:59 | 43.8 MB gz | Full multi-year; 0 duplicate / 0 out-of-order timestamps |
| **ES** | 3,645,280 | 2016-05-29 22:01 | 2026-10-20 23:59 | 37.6 MB gz | Full multi-year; 0 duplicate / 0 out-of-order |
| **GC** | 371,350 | **2025-09-19 00:00** | **2026-10-08 20:49** | 4.66 MB gz | **Only ~1 year**; 2025 99,364 rows, 2026 271,986; no 2020–2024 |
| SI | 361,357 | 2025-09-19 00:00 | 2026-10-09 13:49 | not converted | ~1 year only |

- Timestamps are UTC; NY conversion confirms the expected CME Globex 24h
  session with the daily maintenance gap at **17:00–17:59 NY** (verified
  missing NY hour 17) and weekend gaps. Hour counts are otherwise regular
  across 2026 (~12k bars/year-hour). Row counts ~350k/year are consistent with
  a nearly complete 1-minute 24h/5d session calendar.
- **NQ cross-check vs existing Tickstream NQ 1m preview (Feb–Mar 2025):**
  54,926 common minutes; median close difference **0.0 bps** (p10 −0.11 bps,
  p90 0.0); median volume difference 0. This confirms bar alignment/scale for
  NQ over the overlapping period. (HF has 1,441 extra Feb–Mar bars, likely
  roll-day/partial-day handling differences.)
- **Continuous-contract/roll caveat:** files have no contract symbol/month or
  roll table. Quarterly roll dates (Mar/Jun/Sep/Dec) in 2024–2025 show no
  large gap/min jumps in 12:00–16:00 UTC windows inspected, suggesting vendor
  continuous stitching/adjustment, but we cannot certify roll adjustment from
  these files alone. For a confirmatory test, define roll windows/exclusions
  or obtain contract-level data; do not assume unadjusted roll jumps are absent.
- **No multi-year tick/quote data:** tick files on HF start 2025-09-19 and run
  to 2026-10 (NQ 68 files ≈620.6 MB; GC 16 files ≈76.5 MB). Sample schemas:
  `price, volume, ask` (trade price + ask, no bid column); sample spread proxy
  `ask − price`: NQ median 0.5 index pts (=2 ticks), p10/p90 0.5/1.0; GC
  median 0.4 pts (=4 ticks), p10/p90 0.2/0.5. These are not true bid/ask
  quotes and cannot recover historical 2020–2025 spread regimes.

## 3. Cost-to-range / tick economics

Contract ticks: NQ 0.25 index pts × $20 = **$5/tick**; ES 0.25 × $50 =
**$12.50/tick**; GC 0.10 × 100 oz = **$10/tick**. Exact exchange, clearing,
NFA and broker commission schedule is not in the repo; need broker/exchange
schedule or a stated all-in per-contract assumption.

Median rolling 60-minute high-low range (R60, bps of price) and 2/3-tick cost
relative to R60 (excluding fees beyond tick proxy):

| Symbol | 2020 R60 | 2022 R60 | 2024 R60 | 2025 R60 | 2026 R60 | 2-tick/R60 recent | 3-tick/R60 recent |
|---|---:|---:|---:|---:|---:|---:|---:|
| **NQ** | 36.4 bps | 42.0 | 20.9 | 23.3 | 28.5 | ~0.9–1.3% | ~1.4–1.9% |
| **GC** | — | — | — | 35.4 | 40.0 | ~1.1–1.4% | ~1.7–2.1% |
| ES | 31.2 | 32.9 | 14.4 | 18.1 | 18.4 | ~3.7–6.3% | ~5.5–9.5% |

For reference, FX R60 ~17 bps with 1.2-pip round-trip cost (~1.1 bps) was
~6.5% cost/R60. **NQ/GC have ~3–5× lower tick/R60 cost than FX** (ES less
favourable than NQ because tick/R60 is higher). On 1m range itself the cost
ratio is higher (NQ 1m median range 2.3–4.7 bps; 3-tick ≈ 0.26–0.75 bps →
~8–20% depending year), so the advantage depends strongly on event/horizon
geometry.

## 4. Gaps/blockers before a futures confirmatory test

1. **GC coverage:** only 2025-09-19..2026-10-08 (~1 year) — cannot fit dev
   2020–2023 or have a multi-year val/legacy split. NQ/ES have full 2016–2026
   1m history. Options: (a) NQ as primary confirmatory, GC as recent
   external/secondary check only; or (b) acquire multi-year GC 1m contract data
   from a paid vendor (CME DataMine / Databento / Polygon / FirstRate etc.).
2. **Roll-aware contract data:** continuous files lack contract month/roll
   table; need verification/roll exclusions or contract-level data.
3. **Historical quotes/spread:** no full multi-year bid/ask/order-book; only
   recent tick sample price/ask; cost model must use conservative tick/fee
   assumptions and stress scenarios; exact broker/exchange fee schedule needed.
4. **6E futures** not in HF futures set (only ES/NQ/GC/SI); Yahoo 6E only 60m
   2y/5m 60d; exclude 6E from futures confirmatory unless acquired.
5. **External validity:** vendor continuous series/provenance is one data
   source, not exchange-audited; publication/certification caveats.

## 5. Proposed next step (not yet pre-registered)

- Pre-register **FUT-1** with **NQ as the primary confirmatory market** using
  full 2016–2026 1m data (dev 2020–2023, val 2024–2025, legacy 2026, yearly
  WF), futures-specific CME Globex/RTH session definitions, roll-window
  exclusions, causal 15m HAR/wavelet/quadratic/HMM CE-style features, matched
  event study and L3 execution grid using NQ $5/tick + conservative all-in
  fee/spread scenarios (e.g. 2/3/4/6 ticks round-trip).
- Use **GC as a recent external check only** (2025-09..2026-10) until
  multi-year GC data is acquired; do not call GC confirmatory from a 1-year
  sample.
- Acquire exact CME/broker fee schedule and either multi-year GC contract-level
  1m + roll table or explicitly accept the continuous-vendor limitation before
  running the confirmatory protocol.

No futures trades/results have been analysed yet; only data acquisition/audit.
