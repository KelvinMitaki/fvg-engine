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
- [ ] Algo Trading enabled in toolbar (for later EA execution).
- [ ] `File → Open Data Folder` → note path to `MQL5/Files` (journals) and `MQL5/Logs` / terminal logs.
- [ ] Keep Mac awake during London/NY sessions (sleep stops the EA and terminal).

## Notes

- Python is not needed for the EA runtime path. Optional offline Python analysis uses the Mac's Homebrew Python 3.12.
- No VPS needed for local development/forward testing.
- We will write MQL5 files in `src/mql5/` and copy/compile them in MetaEditor; location of `MQL5/Experts` inside the MT5 data folder to be confirmed after install.
