"""NSE indices and stocks, from NSE's official MCP service (config/nse.toml).

MCP is a JSON message format sent over a normal HTTPS POST, so `requests` is all that is needed; no AI is involved.
"""
import json
import logging
import time

import requests

from common import items
from common.http_client import REFUSED, make_session, request

log = logging.getLogger(__name__)


class Mcp:
    """One connection to the MCP server. Opens on first use; call close() after an error to start afresh."""

    def __init__(self, http, cfg):
        self.http, self.cfg, self.session, self.count = http, cfg, None, 0

    def close(self):
        self.session = None

    def _send(self, method, params, reply=True):
        body = {"jsonrpc": "2.0", "method": method, "params": params}
        if reply:
            self.count += 1
            body["id"] = self.count
        resp = request(self.session, self.http, self.cfg["url"], body=body)
        if not reply:
            return None
        if resp.headers.get("Mcp-Session-Id"):
            self.session.headers["Mcp-Session-Id"] = resp.headers["Mcp-Session-Id"]
        msg = self._message(resp, body["id"])
        if "error" in msg:
            raise RuntimeError(f"MCP error for {method}: {msg['error']}")
        return msg["result"]

    @staticmethod
    def _message(resp, wanted):
        """The reply is plain JSON or an event stream ("data: {...}" lines)."""
        body = resp.content.decode("utf-8")
        if "event-stream" not in resp.headers.get("Content-Type", ""):
            return json.loads(body)
        for block in body.replace("\r\n", "\n").split("\n\n"):
            data = "\n".join(ln[5:].lstrip() for ln in block.split("\n") if ln.startswith("data:"))
            if data and (msg := json.loads(data)).get("id") == wanted:
                return msg
        raise RuntimeError("MCP reply had no answer in it")

    def call(self, tool, arguments):
        """Run one MCP tool and return its JSON."""
        if self.session is None:
            self.session = make_session(self.http)
            self.session.headers["Accept"] = "application/json, text/event-stream"
            hello = self._send("initialize", {"protocolVersion": self.cfg["protocol_version"], "capabilities": {},
                                              "clientInfo": {"name": self.http["user_agent"], "version": "1.0"}})
            self.session.headers["MCP-Protocol-Version"] = hello["protocolVersion"]
            self._send("notifications/initialized", {}, reply=False)
        result = self._send("tools/call", {"name": tool, "arguments": arguments})
        content = "".join(c.get("text", "") for c in result["content"])
        if result.get("isError"):
            raise RuntimeError(f"MCP tool {tool} failed: {content[:200]}")
        return json.loads(content)


def _records(obj, name_field):
    """Every record that has the name field, however deeply the reply nests it."""
    if isinstance(obj, dict):
        if name_field in obj:
            yield obj
        for value in obj.values():
            yield from _records(value, name_field)
    elif isinstance(obj, list):
        for value in obj:
            yield from _records(value, name_field)


def _pick(records, src, category, now, symbols=None):
    """The wanted symbols, in the config's order. A symbol NSE did not send is logged, not invented."""
    found = {}
    for rec in records:
        found.setdefault(rec[src["name_field"]], rec)
    out, f = [], src["fields"]
    for symbol in symbols or src["symbols"]:
        rec = found.get(symbol)
        if rec is None:
            log.warning("NSE did not send %s", symbol)
            continue
        ltp, change, pct = (items.number(rec.get(f[k])) for k in ("ltp", "change", "pct_change"))
        close = items.number(rec.get(f["prev_close"])) if "prev_close" in f else None
        if ltp and close:
            change, pct = round(ltp - close, 2), round((ltp - close) / close * 100, 2)
        out.append(items.make("nse", category, symbol, symbol, now, ltp=ltp, change=change, pct_change=pct,
                              exchange_time=items.when(rec.get(f["exchange_time"]), src["time_format"], now.tzinfo)))
    if not out:
        raise RuntimeError(f"NSE sent none of the {category} in config/nse.toml")
    return out


class Indices:
    def __init__(self, cfg):
        self.src, self.mcp = cfg["nse"]["indices"], Mcp(cfg["settings"]["http"], cfg["nse"]["mcp"])

    def fetch(self, now):
        try:
            reply = self.mcp.call(self.src["tool"], self.src["arguments"])
        except Exception:
            self.mcp.close()
            raise
        return _pick(_records(reply, self.src["name_field"]), self.src, "indices", now)


class Stocks:
    def __init__(self, cfg):
        self.src = cfg["nse"]["stocks"]
        self.mcp = Mcp({**cfg["settings"]["http"], "max_retries": self.src["max_retries"]}, cfg["nse"]["mcp"])

    def fetch(self, now):
        """One request per first letter. A letter without an answer is left out: its stocks keep their last price."""
        records, answered, in_a_row, problem = [], set(), 0, None
        letters = sorted({s[0] for s in self.src["symbols"]})
        for letter in letters:
            try:
                reply = self.mcp.call(self.src["tool"], {"limit": self.src["limit"], "symbolFilter": letter})
            except Exception as err:  # noqa: BLE001 - the other letters may still work
                problem, in_a_row = err, in_a_row + 1
                if not isinstance(err, requests.Timeout):
                    self.mcp.close()                                  # start a new connection
                refused = isinstance(err, requests.HTTPError) and err.response is not None \
                    and err.response.status_code in REFUSED
                if refused or in_a_row >= self.src["give_up_after"]:
                    break
                continue
            in_a_row = 0
            answered.add(letter)
            rows = list(_records(reply, self.src["name_field"]))
            if len(rows) >= self.src["limit"]:
                log.warning("stocks starting with %s: list was cut at %s rows", letter, self.src["limit"])
            records += rows
            time.sleep(self.mcp.cfg["pause_seconds"])
        if not answered:
            raise problem
        if problem is not None:
            log.warning("NSE is slow (%s): no answer for stocks starting with %s - keeping their last prices",
                        type(problem).__name__, ", ".join(x for x in letters if x not in answered))
        return _pick(records, self.src, "stocks", now, [s for s in self.src["symbols"] if s[0] in answered])
