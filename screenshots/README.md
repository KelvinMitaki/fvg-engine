# Screenshots / labelled examples

Drop reference screenshots here (or send Discord links and they get downloaded here).

## Naming

```text
<TOPIC>/<SYMBOL>_<TF>_<YYYYMMDD-HHMM ET>_<LABEL>_<short-note>.png
```

Examples:

- `m1-mss/US30_M1_20261114-1032_VALID_clean-displacement.png`
- `m1-mss/US30_M1_20261114-1045_INVALID_wick-only-break.png`
- `fx-m5/EURUSD_M5_20261201-0830_VALID_mss-fvg.png`

If the Discord image link is copied, the signed CDN URL expires after about a day, so send links soon or save into this folder directly.

## Bulk import

Put the pasted links (with optional labels on the same line) into a text file, e.g. `data/discord_links.txt` (git-ignored so signed URLs are not committed), then run:

```sh
python3 scripts/dl_discord.py data/discord_links.txt
```

- saves originals to `screenshots/inbox/` as `<index>_<attachment_id>_<original-file-name>`
- writes `screenshots/inbox/manifest_<UTC timestamp>.tsv` (index, label, attachment ID, file, expiry, status, bytes) — signatures are not stored
- `media.discordapp.net` preview links are rewritten to original `cdn.discordapp.com` files
- warns/skips links whose `ex` expiry has passed; failed downloads are listed for re-copying

## Labels

- `VALID` — rule example that should qualify
- `INVALID` — near miss that must be rejected (say why in the note if known)
