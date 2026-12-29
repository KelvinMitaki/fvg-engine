"""Configuration loading and path resolution for Storm Radar."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = REPO_ROOT / "live" / "storm_radar_config.json"


def _default_feed_candidates(subdir: str) -> list[Path]:
    home = Path.home()
    candidates = []
    env = os.environ.get("STORM_RADAR_FEED_DIR")
    if env:
        candidates.append(Path(env).expanduser())
    candidates.extend([
        home / "Library/Application Support/net.metaquotes.wine.metatrader5/"
               "drive_c/Program Files/MetaTrader 5/MQL5/Files" / subdir,
        home / "Library/Application Support/net.metaquotes.wine.metatrader5/"
               "drive_c/Program Files/MetaTrader 5/MQL5/Files",
        home / ".wine/drive_c/Program Files/MetaTrader 5/MQL5/Files" / subdir,
    ])
    appdata = os.environ.get("APPDATA")
    if appdata:
        candidates.append(Path(appdata) / "MetaQuotes/Terminal/Common/Files" / subdir)
    return candidates


@dataclass
class SymbolCfg:
    logical: str
    cls: str
    broker: str
    aliases: list[str]
    currencies: list[str]
    reversal_provenance: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "logical": self.logical,
            "class": self.cls,
            "broker": self.broker,
            "aliases": list(self.aliases),
            "currencies": list(self.currencies),
            "reversal_provenance": self.reversal_provenance,
        }


@dataclass
class Config:
    path: Path
    raw: dict[str, Any]
    symbols: list[SymbolCfg]
    feed_dir: Path | None = None

    @property
    def symbols_by_logical(self) -> dict[str, SymbolCfg]:
        return {s.logical: s for s in self.symbols}

    @property
    def state_dir(self) -> Path:
        p = Path(self.raw.get("state_dir", "live/state"))
        return p if p.is_absolute() else REPO_ROOT / p

    @property
    def models_dir(self) -> Path:
        p = Path(self.raw.get("models_dir", "live/models"))
        return p if p.is_absolute() else REPO_ROOT / p

    def get(self, key: str, default: Any = None) -> Any:
        return self.raw.get(key, default)

    def section(self, key: str) -> dict[str, Any]:
        v = self.raw.get(key)
        return v if isinstance(v, dict) else {}

    def resolve_feed_dir(self, override: str | None = None) -> Path:
        if override:
            self.feed_dir = Path(override).expanduser()
            return self.feed_dir
        cfg_feed = self.raw.get("feed_dir")
        if cfg_feed:
            p = Path(cfg_feed).expanduser()
            if not p.is_absolute():
                p = REPO_ROOT / p
            self.feed_dir = p
            return p
        subdir = str(self.raw.get("feed_subdir", "StormRadar"))
        for cand in _default_feed_candidates(subdir):
            if cand.exists():
                self.feed_dir = cand
                return cand
        # default to canonical mac path even if absent
        self.feed_dir = _default_feed_candidates(subdir)[0]
        return self.feed_dir


def load_config(path: str | Path | None = None) -> Config:
    p = Path(path).expanduser() if path else DEFAULT_CONFIG_PATH
    if not p.is_absolute():
        p = REPO_ROOT / p
    raw = json.loads(p.read_text(encoding="utf-8"))
    symbols: list[SymbolCfg] = []
    seen = set()
    for s in raw.get("symbols", []):
        logical = str(s["logical"]).upper()
        if logical in seen:
            raise ValueError(f"duplicate logical symbol {logical}")
        seen.add(logical)
        aliases = [str(a) for a in s.get("aliases", [])]
        broker = str(s.get("broker", logical))
        if broker not in aliases:
            aliases.insert(0, broker)
        symbols.append(SymbolCfg(
            logical=logical,
            cls=str(s.get("class", "fx")).lower(),
            broker=broker,
            aliases=aliases,
            currencies=[str(c).upper() for c in s.get("currencies", [])],
            reversal_provenance=str(s.get("reversal_provenance", "own_history")),
        ))
    cfg = Config(path=p, raw=raw, symbols=symbols)
    return cfg
