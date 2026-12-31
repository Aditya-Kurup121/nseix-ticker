"""NSE IX contracts from nseix.com (config/nseix.toml): Live Watch, plus the settlement price of index futures
that have no live price."""
import csv
import io
import logging
from datetime import datetime, timedelta

from common import items
from common.http_client import make_session, request

log = logging.getLogger(__name__)


def _expiry(value, fmt):
    """29-Dec-2026 / 29-DEC-2026 -> 2026-12-29"""
    value = items.text(value)
    return datetime.strptime(value, fmt).date().isoformat() if value else None


class NseIx:
    def __init__(self, cfg):
        self.cfg, self.http = cfg["nseix"], cfg["settings"]["http"]
        self.session = make_session(self.http)
        self.settled, self.settled_checked = {}, None      # {symbol: item values}, time of the last check

    def fetch(self, now):
        rows = self._live_watch(now)
        return self._add_settlement(rows, now) if self.cfg["settlement"]["enabled"] else rows

    # ---------- live prices ----------
    def _live_watch(self, now):
        src, f = self.cfg["live_watch"], self.cfg["live_watch"]["fields"]
        data = request(self.session, self.http, src["url"]).json()
        for key in src["json_path"]:
            data = data[key]
        out = {}
        for rec in (r for group in data for r in group[src["records_field"]]):
            missing = [api for api in f.values() if api not in rec]
            if missing:
                raise RuntimeError(f"Live Watch no longer has the field(s) {missing} - update config/nseix.toml")
            category = self.cfg["categories"].get(rec[f["instrument"]])
            if category is None:
                category = "other"
                log.warning("new instrument type %r - add it to [categories]", rec[f["instrument"]])
            ltp, close = items.number(rec[f["ltp"]]), items.number(rec[f["prev_close"]])
            change, pct = items.number(rec[f["change"]]), items.number(rec[f["pct_change"]])
            if ltp and close:                              # the site sends "-" when the price has not changed
                change = round(ltp - close, 4) if change is None else change
                pct = round(change / close * 100, 2) if pct is None else pct
            dated = category not in self.cfg["display"]["no_expiry"]
            item = items.make("nseix", category, rec[f["symbol"]], self._name(rec[f["symbol"]]), now,
                              ltp=ltp, change=change, pct_change=pct,
                              expiry=_expiry(rec[f["expiry"]], src["expiry_format"]) if dated else None,
                              strike=items.number(rec[f["strike"]]), option_type=items.text(rec[f["option_type"]]),
                              exchange_time=items.when(rec[f["exchange_time"]], src["time_format"], now.tzinfo))
            if item["id"] not in out or out[item["id"]]["ltp"] is None:   # same contract twice: keep the priced one
                out[item["id"]] = item
        return list(out.values())

    def _name(self, symbol):
        return self.cfg["display"]["names"].get(symbol, symbol)

    # ---------- settlement prices ----------
    def _add_settlement(self, rows, now):
        """Index futures without any live price get their nearest contract's settlement price."""
        src = self.cfg["settlement"]
        due = self.settled_checked is None or now - self.settled_checked >= timedelta(minutes=src["check_every_minutes"])
        if due or any(s["expiry"] < now.date().isoformat() for s in self.settled.values()):
            try:
                self.settled, self.settled_checked = self._read_settlement(now), now
            except Exception as err:  # noqa: BLE001 - keep the last known ones (tried again next minute)
                log.error("settlement prices failed, keeping the last known ones: %s", err)
                self.settled = {k: v for k, v in self.settled.items() if v["expiry"] >= now.date().isoformat()}
        live = {r["symbol"] for r in rows if r["category"] == "index_futures" and r["ltp"] is not None}
        extra = [items.make("nseix", "index_futures", symbol, self._name(symbol), now, price_type="settlement", **values)
                 for symbol, values in self.settled.items() if symbol not in live]
        replaced = {e["id"] for e in extra}
        return [r for r in rows if r["id"] not in replaced] + extra

    def _read_settlement(self, now):
        src = self.cfg["settlement"]
        latest = request(self.session, self.http, src["latest_url"]).json()[0][src["latest_field"]]
        if not latest.startswith(src["allowed_host"]):
            raise RuntimeError(f"unexpected settlement file address: {latest}")
        day, prices = self._file(latest)
        before = {}
        for back in range(1, src["look_back_days"] + 1):   # the previous trading day's file, for the change
            earlier = day - timedelta(days=back)
            if earlier.weekday() not in self.cfg["hours"]["weekdays"]:
                continue
            try:
                found, before = self._file(src["file_url"].format(date=earlier.strftime(src["file_date_format"])), 0)
                if found < day:
                    break
            except Exception as err:  # noqa: BLE001 - no file that day (holiday)
                log.info("no settlement file for %s (%s)", earlier, type(err).__name__)
            before = {}
        out = {}
        for symbol in src["symbols"]:
            expiries = sorted(e for s, e in prices if s == symbol and e >= now.date().isoformat())
            if not expiries:
                log.warning("no settlement price for %s", symbol)
                continue
            key = (symbol, expiries[0])
            price, old = prices[key], before.get(key)
            change = round(price - old, 4) if old else None
            out[symbol] = {"ltp": price, "change": change, "expiry": expiries[0],
                           "pct_change": round(change / old * 100, 2) if old else None,
                           "exchange_time": datetime.combine(day, datetime.min.time(), now.tzinfo).isoformat()}
        return out

    def _file(self, url, retries=None):
        """(date, {(symbol, expiry): price}) from one settlement CSV."""
        src, c = self.cfg["settlement"], self.cfg["settlement"]["columns"]
        body = request(self.session, self.http, url, retries=retries).content.decode("utf-8-sig")
        if not body.startswith(c["date"]):
            raise RuntimeError("not a settlement file")
        day, prices = None, {}
        for row in csv.DictReader(io.StringIO(body)):
            price = items.number(row[c["price"]])
            if row[c["instrument"]] == src["instrument"] and price:
                day = datetime.strptime(row[c["date"]], src["date_format"]).date()
                prices[row[c["symbol"]], _expiry(row[c["expiry"]], src["date_format"])] = price
        if day is None:
            raise RuntimeError("settlement file has no prices")
        return day, prices
