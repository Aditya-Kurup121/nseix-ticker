"""Reads the settings in config/*.toml (Python's built-in tomllib, no extra package)."""
import tomllib
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load():
    """{'settings', 'nse', 'nseix', 'display', 'tz'}"""
    cfg = {}
    for name in ("settings", "nse", "nseix", "display"):
        with open(ROOT / "config" / f"{name}.toml", "rb") as fh:
            cfg[name] = tomllib.load(fh)
    sign, hours, minutes = (lambda t: (-1 if t[0] == "-" else 1, int(t[1:3]), int(t[4:6])))(
        cfg["settings"]["project"]["utc_offset"])
    cfg["tz"] = timezone(sign * timedelta(hours=hours, minutes=minutes))
    if cfg["settings"]["refresh"]["every_seconds"] < 10:
        raise SystemExit("config/settings.toml: every_seconds must be at least 10")
    return cfg


def folder(cfg, key):
    path = ROOT / cfg["settings"]["project"][key]          # a full path in the config replaces ROOT
    path.mkdir(parents=True, exist_ok=True)
    return path


def now(cfg):
    return datetime.now(cfg["tz"])
