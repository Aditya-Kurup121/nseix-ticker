"""Runs the scrapers once a minute and keeps data/latest.json up to date."""
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

from common import config, storage
from common.hours import is_open
from scrapers.nse import Indices, Stocks
from scrapers.nseix import NseIx

log = logging.getLogger(__name__)


class Source:
    """One feed: its scraper, last good prices and last error."""

    def __init__(self, name, scraper, hours, keep_missing):
        self.name, self.scraper, self.hours = name, scraper, hours
        self.keep_missing = keep_missing       # fixed list (NSE): a symbol missing from one reply keeps its last price
        self.items, self.error, self.last_success = [], None, None
        self.done_once, self.last_try = False, None

    def due(self, now, retry):
        """Every round while the market is open. When closed: only until one fetch has worked, then no requests."""
        if is_open(self.hours, now, grace=True):
            return True
        return not self.done_once and (self.last_try is None or now - self.last_try >= retry)

    def update(self, now):
        """Fetch; on any error keep the last good prices. Returns the new rows."""
        self.last_try = now
        started = time.monotonic()
        try:
            rows = self.scraper.fetch(now)
        except Exception as err:  # noqa: BLE001 - one broken feed must not stop the others
            self.error = f"{type(err).__name__}: {err}"[:300]
            log.error("%s failed, keeping the last good prices - %s", self.name, self.error)
            return []
        if self.keep_missing:
            new = {r["id"] for r in rows}
            if any(i["id"] not in new for i in self.items):      # keep every item in its place
                self.items = list({**{i["id"]: i for i in self.items}, **{r["id"]: r for r in rows}}.values())
            else:
                self.items = rows
        else:
            self.items = rows
        self.error, self.done_once = None, True
        self.last_success = now.isoformat(timespec="seconds")
        log.info("%s: %d items in %.1f s", self.name, len(rows), time.monotonic() - started)
        return rows


def status(item, open_now, newest, now, limit):
    """live / closed / stale / settlement / no_price"""
    if item["ltp"] is None:
        return "no_price"
    if item["price_type"] == "settlement":
        return "settlement"
    if not open_now:
        return "closed"
    fetched = datetime.fromisoformat(item["fetched_at"])
    if now - fetched > limit or (newest is not None and now - newest > limit):   # not fetched, or the feed is frozen
        return "stale"
    return "live"


class Runner:
    def __init__(self, cfg):
        self.cfg, s = cfg, cfg["settings"]
        self.latest = config.folder(cfg, "data_dir") / s["project"]["latest_file"]
        self.limit = timedelta(minutes=s["refresh"]["stale_after_minutes"])
        self.retry = timedelta(minutes=s["refresh"]["closed_retry_minutes"])
        self.sources, self.lock = [], threading.Lock()
        if cfg["nse"]["indices"]["enabled"]:
            self.sources.append(Source("nse_indices", Indices(cfg), cfg["nse"]["hours"], True))
        if cfg["nse"]["stocks"]["enabled"]:
            self.sources.append(Source("nse_stocks", Stocks(cfg), cfg["nse"]["hours"], True))
        if cfg["nseix"]["live_watch"]["enabled"]:
            self.sources.append(Source("nseix", NseIx(cfg), cfg["nseix"]["hours"], False))
        self._restore()
        year = str(config.now(cfg).year)
        for name in ("nse", "nseix"):
            if not any(h.startswith(year) for h in cfg[name]["hours"]["holidays"]):
                log.warning("config/%s.toml has no holidays for %s - add them", name, year)

    def _restore(self):
        """After a restart, begin with the last saved prices (only symbols that are still in the config)."""
        saved = storage.load_latest(self.latest) or {}
        wanted = {"nse_indices": set(self.cfg["nse"]["indices"]["symbols"]),
                  "nse_stocks": set(self.cfg["nse"]["stocks"]["symbols"])}
        for src in self.sources:
            src.items = [{k: v for k, v in i.items() if k not in ("feed", "status")} for i in saved.get("items", [])
                         if i.get("feed") == src.name and (src.name not in wanted or i["symbol"] in wanted[src.name])]
            src.last_success = saved.get("sources", {}).get(src.name, {}).get("last_success")

    def round(self, now=None):
        """Every feed once, side by side (each feed sends one request at a time)."""
        now = now or config.now(self.cfg)
        with ThreadPoolExecutor(max(len(self.sources), 1)) as pool:
            list(pool.map(lambda s: self._one(s, now), self.sources))
        return self._save(now)

    def _one(self, src, now):
        """Fetch one feed if it is due and save at once, so that a slow feed never holds back the others."""
        if not src.due(now, self.retry):
            return
        rows = src.update(now)
        with self.lock:
            if rows and self.cfg["settings"]["project"]["save_daily_csv"]:
                storage.append_history(self.latest.parent / "history", now.date(), rows)
        self._save(max(now, config.now(self.cfg)))

    def _save(self, now):
        with self.lock:
            payload = self.payload(now)
            storage.save_latest(self.latest, payload)
        return payload

    def payload(self, now):
        out = {"generated_at": now.isoformat(timespec="seconds"), "sources": {}, "items": []}
        for src in self.sources:
            open_now = is_open(src.hours, now)
            times = [datetime.fromisoformat(i["exchange_time"]) for i in src.items
                     if i["exchange_time"] and i["price_type"] == "ltp"]
            newest = max(times, default=None)
            out["sources"][src.name] = {"market_open": open_now, "last_success": src.last_success, "error": src.error,
                                        "newest_price": newest.isoformat() if newest else None, "items": len(src.items)}
            out["items"] += [{**i, "feed": src.name, "status": status(i, open_now, newest, now, self.limit)}
                             for i in src.items]
        return out

    def forever(self):
        """Each feed has its own once-a-minute loop. A feed that needs longer than a minute starts again at the next one."""
        for src in self.sources:
            threading.Thread(target=self._loop, args=(lambda src=src: self._one(src, config.now(self.cfg)),),
                             name=src.name, daemon=True).start()
        self._loop(lambda: self._save(config.now(self.cfg)))      # keeps "closed" and "stale" up to date

    def _loop(self, work):
        every = self.cfg["settings"]["refresh"]["every_seconds"]
        while True:
            try:
                work()
            except Exception:  # noqa: BLE001 - e.g. disk full; try again next minute
                log.exception("this round failed")
            time.sleep(every - time.time() % every)            # start of the next minute
