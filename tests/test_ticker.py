"""Offline tests (no website is called):  python -m unittest -v"""
import copy
import csv
import json
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import requests

from common import config, items, storage
from common.hours import is_open
from runner import Runner
from scrapers.nse import Stocks
from scrapers import nse, nseix

CFG = config.load()
TZ = CFG["tz"]


def at(text):
    return datetime.fromisoformat(text).replace(tzinfo=TZ)


class Reply:
    def __init__(self, data):
        self.content = data.encode() if isinstance(data, str) else json.dumps(data).encode()

    def json(self):
        return json.loads(self.content)


def contract(symbol="NIFTY", kind="FUTIDX", ltp="25,177.00", close="25204.50", change="-27.50", pct="-0.11", **kw):
    return {"INSTRUMENTTYPE": kind, "SYMBOL": symbol, "EXPIRYDATE": "25-Jan-2027", "OPTIONTYPE": "-", "STRIKEPRICE": "-",
            "LASTPRICE": ltp, "CLOSE": close, "CHANGE": change, "PERCHANGE": pct, "LTT": "30-Dec-2026 16:27:32", **kw}


def settlement(day, price):
    return f"DATE,INSTRUMENT TYPE,SYMBOL,EXPIRY DATE,STRIKE,OPTION TYPE,SETTLEMENT PRICE\n" \
           f"{day},FUTIDX,BANKNIFTY,25-JAN-2027,0,FF,{price}\n{day},FUTIDX,NIFTY,25-JAN-2027,0,FF,25204.5\n"


class NseIxTest(unittest.TestCase):
    NOW = at("2026-12-30 16:28")

    def site(self, contracts, settle_ok=True):
        def request(session, http, url, **kw):
            if "streamer" in url:
                return Reply({"MBP_data_Market_Watch": [{"token_number": 1, "token_data": contracts}]})
            if not settle_ok:
                raise RuntimeError("down")
            if "daily-settlement" in url:
                return Reply([{"FILE_NAME": "https://www.nseix.com/api/content/daily_report/G_T_DSP_INDEX_30122026.csv"}])
            if "30122026" in url:
                return Reply(settlement("30-DEC-2026", 62843))
            if "28122026" in url:
                return Reply(settlement("28-DEC-2026", 63047))
            raise RuntimeError("404")                      # 29-Dec: as if it was a holiday
        return mock.patch.object(nseix, "request", request)

    def rows(self, contracts):
        with self.site(contracts):
            return {(r["symbol"], r["price_type"]): r for r in nseix.NseIx(CFG).fetch(self.NOW)}

    def test_live_price(self):
        r = self.rows([contract()])["NIFTY", "ltp"]
        self.assertEqual((r["ltp"], r["change"], r["pct_change"], r["expiry"]), (25177.0, -27.5, -0.11, "2027-01-25"))

    def test_dash_change_means_unchanged(self):
        r = self.rows([contract(ltp="100", close="100", change="-", pct="-")])["NIFTY", "ltp"]
        self.assertEqual((r["change"], r["pct_change"]), (0, 0))

    def test_no_price_is_replaced_by_settlement_with_change_over_a_holiday(self):
        rows = self.rows([contract("BANKNIFTY", "Index Futures", "-", "-", "-", "-", LTT="-")])
        self.assertNotIn(("BANKNIFTY", "ltp"), rows)
        r = rows["BANKNIFTY", "settlement"]
        self.assertEqual((r["ltp"], r["change"], r["pct_change"]), (62843.0, -204.0, -0.32))

    def test_live_index_has_no_settlement_row(self):
        self.assertNotIn(("NIFTY", "settlement"), self.rows([contract()]))

    def test_settlement_failure_keeps_the_last_ones(self):
        scraper = nseix.NseIx(CFG)
        with self.site([contract()]):
            scraper.fetch(self.NOW)
        with self.site([contract()], settle_ok=False):
            rows = scraper.fetch(self.NOW + timedelta(hours=1))
        self.assertEqual({r["symbol"] for r in rows}, {"NIFTY", "BANKNIFTY"})

    def test_us_stock_has_no_expiry_and_option_keeps_strike(self):
        rows = self.rows([contract("TSLA", "USAIDR", EXPIRYDATE="31-Dec-2035"),
                          contract("NIFTY", "OPTIDX", OPTIONTYPE="CE", STRIKEPRICE="25,000.00")])
        self.assertIsNone(rows["TSLA", "ltp"]["expiry"])
        self.assertEqual((rows["NIFTY", "ltp"]["strike"], rows["NIFTY", "ltp"]["option_type"]), (25000.0, "CE"))

    def test_renamed_field_is_an_error_not_a_blank_price(self):
        bad = contract()
        bad["LTP"] = bad.pop("LASTPRICE")
        with self.assertRaisesRegex(RuntimeError, "LASTPRICE"):
            self.rows([bad])


class HoursTest(unittest.TestCase):
    def test_hours(self):
        ix, eq = CFG["nseix"]["hours"], CFG["nse"]["hours"]
        for text, want in [("2026-12-30 10:00", True), ("2026-12-30 15:50", False), ("2026-12-31 01:30", True),
                           ("2027-01-02 02:00", True), ("2027-01-02 03:00", False), ("2027-01-03 12:00", False)]:
            self.assertEqual(is_open(ix, at(text)), want, text)
        self.assertFalse(is_open(eq, at("2026-12-30 15:45")))
        self.assertTrue(is_open(eq, at("2026-12-30 15:45"), grace=True))
        self.assertFalse(is_open({**eq, "holidays": ["2026-12-30"]}, at("2026-12-30 10:00")))

    def test_2027_holidays(self):
        ix, eq = CFG["nseix"]["hours"], CFG["nse"]["hours"]
        for hours in (ix, eq):
            for day in hours["holidays"]:
                self.assertFalse(is_open(hours, at(day + " 11:00")), day)
        self.assertTrue(is_open(ix, at("2027-01-26 01:00")))        # Monday's Session 2 still runs into the holiday
        self.assertFalse(is_open(ix, at("2027-01-27 01:00")))       # no Session 2 started on the holiday
        self.assertTrue(is_open(ix, at("2027-03-22 11:00")))        # Holi: NSE closed, NSE IX open
        self.assertFalse(is_open(eq, at("2027-03-22 11:00")))
        self.assertTrue(is_open(eq, at("2027-01-27 11:00")))

    def test_muhurat_hours_win_over_the_holiday(self):
        eq = {**CFG["nse"]["hours"], "special_hours": {"2027-10-29": [{"name": "M", "start": "18:00", "end": "19:00"}]}}
        self.assertFalse(is_open(eq, at("2027-10-29 11:00")))
        self.assertTrue(is_open(eq, at("2027-10-29 18:30")))


class RunnerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cfg = copy.deepcopy(CFG)
        self.cfg["settings"]["project"]["data_dir"] = self.tmp.name

    def runner(self, fetch):
        r = Runner(self.cfg)
        r.sources = [s for s in r.sources if s.name == "nse_indices"]
        r.sources[0].scraper = mock.Mock(fetch=mock.Mock(side_effect=fetch))
        return r

    @staticmethod
    def prices(now, symbols=("NIFTY 50", "NIFTY BANK")):
        return [items.make("nse", "indices", s, s, now, ltp=100.0, change=1.0, pct_change=1.0,
                           exchange_time=now.isoformat()) for s in symbols]

    def run_at(self, runner, now):
        with mock.patch.object(config, "now", return_value=now):
            return runner.round(now)

    def test_failure_keeps_price_then_marks_it_stale(self):
        t = at("2026-12-30 10:00")
        r = self.runner(self.prices)
        self.assertEqual({i["status"] for i in self.run_at(r, t)["items"]}, {"live"})
        r.sources[0].scraper.fetch.side_effect = ConnectionError("no internet")
        soon, later = self.run_at(r, t + timedelta(minutes=1)), self.run_at(r, t + timedelta(minutes=10))
        self.assertEqual([i["status"] for i in soon["items"]], ["live", "live"])
        self.assertEqual([(i["ltp"], i["status"]) for i in later["items"]], [(100.0, "stale")] * 2)
        self.assertIn("no internet", later["sources"]["nse_indices"]["error"])

    def test_frozen_feed_is_stale(self):
        t = at("2026-12-30 10:00")
        r = self.runner(lambda now: [{**i, "exchange_time": t.isoformat()} for i in self.prices(now)])
        self.assertEqual({i["status"] for i in self.run_at(r, t + timedelta(minutes=20))["items"]}, {"stale"})

    def test_missing_symbol_keeps_its_last_price(self):
        t = at("2026-12-30 10:00")
        r = self.runner(self.prices)
        self.run_at(r, t)
        r.sources[0].scraper.fetch.side_effect = lambda now: self.prices(now, ("NIFTY 50",))
        got = {i["symbol"]: i["status"] for i in self.run_at(r, t + timedelta(minutes=10))["items"]}
        self.assertEqual(got, {"NIFTY 50": "live", "NIFTY BANK": "stale"})
        r.sources[0].scraper.fetch.side_effect = lambda now: self.prices(now, ("NIFTY BANK",))
        again = [i["symbol"] for i in self.run_at(r, t + timedelta(minutes=11))["items"]]
        self.assertEqual(again, ["NIFTY 50", "NIFTY BANK"])                # same place on the ticker

    def test_closed_market_is_asked_only_once(self):
        t = at("2027-01-03 12:00")                          # Sunday
        r = self.runner(self.prices)
        for minute in range(5):
            out = self.run_at(r, t + timedelta(minutes=minute))
        self.assertEqual(r.sources[0].scraper.fetch.call_count, 1)
        self.assertEqual({i["status"] for i in out["items"]}, {"closed"})

    def test_restart_keeps_prices_and_csv_has_every_round(self):
        t = at("2026-12-30 10:00")
        r = self.runner(self.prices)
        self.run_at(r, t)
        self.run_at(r, t + timedelta(minutes=1))
        again = self.runner(ConnectionError("down"))
        self.assertEqual(len(self.run_at(again, t + timedelta(minutes=2))["items"]), 2)
        with open(Path(self.tmp.name) / "history" / "2026-12-30.csv", encoding="utf-8-sig") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual((len(rows), rows[0]["ltp"]), (4, "100.0"))

    def test_slow_feed_does_not_hold_back_the_others(self):
        t, seen = at("2026-12-30 10:00"), []
        r = Runner(self.cfg)
        r.sources = [s for s in r.sources if s.name in ("nse_indices", "nse_stocks")]
        fast_saved = threading.Event()
        save = storage.save_latest

        def spy(path, payload):
            save(path, payload)
            seen.append({k: v["items"] for k, v in payload["sources"].items()})
            fast_saved.set()

        def slow(now):
            self.assertTrue(fast_saved.wait(5), "the fast feed was not saved first")
            return self.prices(now, ("INFY",))

        r.sources[0].scraper = mock.Mock(fetch=self.prices)
        r.sources[1].scraper = mock.Mock(fetch=slow)
        with mock.patch.object(storage, "save_latest", spy):
            self.run_at(r, t)
        self.assertEqual(seen[0], {"nse_indices": 2, "nse_stocks": 0})
        self.assertEqual(seen[-1], {"nse_indices": 2, "nse_stocks": 1})

    def test_damaged_latest_file_does_not_stop_the_start(self):
        path = Path(self.tmp.name) / "latest.json"
        path.write_text("{half", encoding="utf-8")
        self.assertIsNone(storage.load_latest(path))
        self.runner(self.prices)


class SlowNseTest(unittest.TestCase):
    def test_stock_change_is_worked_out_from_the_previous_close(self):
        src = config.load()["nse"]["stocks"]
        rec = {"symbol": "BSE", "lastTradedPrice": 4102.3, "preClosePrice": 3966.0, "change": 138.7, "perChange": 3.5}
        now = datetime(2026, 12, 31, 11, 40, tzinfo=timezone(timedelta(hours=5, minutes=30)))
        item = nse._pick([rec], src, "stocks", now, ["BSE"])[0]
        self.assertEqual((item["change"], item["pct_change"]), (136.3, 3.44))
        del rec["preClosePrice"]                              # not sent: NSE's own change is used
        self.assertEqual(nse._pick([rec], src, "stocks", now, ["BSE"])[0]["change"], 138.7)

    def stocks(self, bad, error):
        s = Stocks(copy.deepcopy(CFG))
        s.mcp.cfg = {**s.mcp.cfg, "pause_seconds": 0}
        s.asked = []

        def call(tool, args):
            s.asked.append(args["symbolFilter"])
            if args["symbolFilter"] in bad:
                raise error
            return {"rows": [{"symbol": x, "lastTradedPrice": 10, "change": 1, "perChange": 1,
                              "latestTimestamp": "2026-12-31 10:00:00"}
                             for x in s.src["symbols"] if x[0] == args["symbolFilter"]]}
        s.mcp.call = call
        return s

    def test_one_slow_letter_does_not_lose_the_others(self):
        s = self.stocks({"B"}, requests.ReadTimeout("slow"))
        got = {i["symbol"] for i in s.fetch(at("2026-12-31 10:00"))}
        self.assertEqual(got, {x for x in s.src["symbols"] if x[0] != "B"})

    def test_gives_up_when_nse_does_not_answer_or_refuses(self):
        s = self.stocks(set("ABCDEFGHIJKLMNOPQRSTUVWXYZ"), requests.ReadTimeout("slow"))
        with self.assertRaises(requests.ReadTimeout):
            s.fetch(at("2026-12-31 10:00"))
        self.assertEqual(len(s.asked), s.src["give_up_after"])
        s = self.stocks({"A"}, requests.HTTPError("no", response=mock.Mock(status_code=403)))
        with self.assertRaises(requests.HTTPError):
            s.fetch(at("2026-12-31 10:00"))
        self.assertEqual(s.asked, ["A"])


class McpTest(unittest.TestCase):
    def test_event_stream_and_error(self):
        resp = mock.Mock(headers={"Content-Type": "text/event-stream"},
                         content='event: message\r\ndata: {"id": 2, "result": {"a": "₹"}}\r\n\r\n'.encode())
        self.assertEqual(nse.Mcp._message(resp, 2)["result"]["a"], "₹")
        with self.assertRaises(RuntimeError):
            nse.Mcp._message(resp, 3)


if __name__ == "__main__":
    unittest.main()
