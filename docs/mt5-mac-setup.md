# MT5 on macOS — Local Setup Notes

## Install

1. Download MetaTrader 5 for macOS from MetaQuotes (or a broker-branded build if required).
2. Install and open the app. On Apple Silicon the macOS build runs via MetaQuotes' bundled Wine.
3. `File → Open an Account` → select broker server → create/open a **demo** account.
4. Record: broker name, server, demo login (do not commit passwords to git), account currency/leverage, expiration.

## Verify

- [ ] Account connected; balance/equity shown.
- [ ] Market Watch shows all required symbols; note exact names/suffixes.
- [ ] Charts open for M1/M5/M15/M30/H1/H2/H3/H4/D1/W1 (MT5 supports H2/H3).
- [ ] Terminal Economic Calendar tab shows events for USD/EUR/GBP/etc.
- [ ] Algo Trading enabled in toolbar (for later EA execution)
- [ ] `File → Open Data Folder` → note path to `MQL5/Files` (journals) and `MQL5/Logs` / terminal logs. (Not available in portable mode; use the known path below.)
- [ ] `File → Open Data Folder` → note path to `MQL5/Files` (journals) and `MQL5/Logs` / terminal logs.
- [ ] Keep Mac awake during London/NY sessions (sleep stops the EA and terminal).

## Notes

- Python is not needed for the EA runtime path. Optional offline Python analysis uses the Mac's Homebrew Python 3.12.
- No VPS needed for local development/forward testing.
- We will write MQL5 files in `src/mql5/` and copy/compile them in MetaEditor; location of `MQL5/Experts` inside the MT5 data folder to be confirmed after install.

## Verified setup (2026-12-25)

- `MetaTrader 5.app` installed from metatrader5.com; runs in portable mode.
- Terminal data path (macOS): `/Users/kelvinmitaki/Library/Application Support/net.metaquotes.wine.metatrader5/drive_c/Program Files/MetaTrader 5`
- `MQL5/Files` for EA journals: `.../MetaTrader 5/MQL5/Files`
- Demo connection confirmed in terminal log: `Pepperstone-Demo` (Pepperstone Group Limited), demo/hedging, 1:400, USD 50,000, 1654 symbols. Account credentials are not stored in this repo.
- Note: the Pepperstone Kenya live account created by mistake remains unfunded/ignored.
- MQL5 toolchain verified: `scripts/compile_mql5.sh <file>` copies `src/mql5/<file>` into `MQL5/Experts/FVGEngine/` and compiles via `MetaEditor64.exe /portable` using the bundled Wine (invoked through a temp `.bat`; direct `/compile:` args are dropped by this Wine build). Compiled clean: `FVGProbe.mq5` → `FVGProbe.ex5`.
- Journal output path: `.../MetaTrader 5/MQL5/Files/` (relative `FileOpen` names land here).
- Running an EA: drag from Navigator → Expert Advisors → `FVGEngine` onto a chart and enable the **Algo Trading** toolbar button. Compiled `.ex5` files already in `MQL5/Experts/FVGEngine/` appear after Navigator refresh (right-click → Refresh).
- Probe run 2026-12-25 (`MQL5/Files/fvg_probe.tsv`): demo/hedging, USD, balance 50,000, leverage 1:400, terminal build 6410, trade allowed + expert allowed. Server time offset `server_minus_gmt_min=120` (UTC+2 winter). All 7 FX symbols exist with plain names, `stops_level=0`, floating spread. MT5 calendar API works on demo (`CalendarValueHistory` returned 83 values, err=0; high-importance events present).
- Market was closed for Christmas at probe time (last tick `2026.12.24 21:55` server), so observed spreads (0–4 points) are not representative; re-check during London/NY.
- History depth in the probe snapshot was uneven/incomplete while MT5 was still syncing; verify full history before any Strategy Tester use.
- Second-profile name check: `US30`, `US500`, `US2000`, `XAUUSD`, `XAGUSD`, `XPTUSD` exist; `US100` and `USOIL` did not match exact names (likely broker-specific names; resolve when we start that profile).

