"""The one common format every price is saved in, whichever website it came from."""
import math
from datetime import datetime

FIELDS = ["id", "source", "category", "symbol", "name", "expiry", "strike", "option_type", "ltp", "change",
          "pct_change", "price_type", "exchange_time", "fetched_at"]


def number(value):
    """"25,177.00" -> 25177.0;  "-", "NA", "" -> None (no price, never 0)."""
    try:
        n = float(str(value).replace(",", "").strip())
    except ValueError:
        return None
    return n if math.isfinite(n) else None


def text(value):
    value = str(value if value is not None else "").strip()
    return None if value in ("", "-", "NA") else value


def when(value, fmt, tz):
    """Website's time text -> ISO time, or None."""
    try:
        return datetime.strptime(str(value).strip(), fmt).replace(tzinfo=tz).isoformat()
    except ValueError:
        return None


def make(source, category, symbol, name, now, *, ltp, change, pct_change, exchange_time=None,
         expiry=None, strike=None, option_type=None, price_type="ltp"):
    ltp = ltp if ltp else None                 # a price of 0 means "not traded"
    if ltp is None:
        change = pct_change = None
    parts = [source, category, symbol, expiry, strike, option_type]
    return dict(zip(FIELDS, [
        "|".join(str(p) for p in parts if p is not None), source, category, symbol, name, expiry, strike, option_type,
        ltp, change, pct_change, price_type, exchange_time, now.isoformat(timespec="seconds")]))
