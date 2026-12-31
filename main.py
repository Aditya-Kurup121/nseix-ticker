"""Office ticker.

    python main.py start   collect every minute AND show the ticker + control panel (what start_ticker.bat does)
    python main.py run     only collect every minute, no pages (Ctrl+C stops it)
    python main.py once    collect one time, then show the prices
    python main.py show    show the prices already saved

    start --no-open        do not open the pages in the browser
"""
import logging
import sys
from logging.handlers import TimedRotatingFileHandler

from common import config, storage


def set_up_logging(cfg):
    s = cfg["settings"]["logging"]
    handlers = [logging.StreamHandler(),
                TimedRotatingFileHandler(config.folder(cfg, "logs_dir") / "scraper.log", when="midnight",
                                         backupCount=s["keep_days"], encoding="utf-8")]
    logging.basicConfig(level=s["level"], format="%(asctime)s | %(levelname)s | %(message)s", handlers=handlers)


def only_one(cfg):
    """Stops a second copy: two would double the requests to NSE. Windows frees the lock when the program ends."""
    fh = open(config.folder(cfg, "data_dir") / "scraper.lock", "w")
    try:
        import msvcrt
        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
    except ImportError:
        pass
    except OSError:
        raise SystemExit("The scraper is already running in another window.")
    return fh


def show(payload):
    if not payload:
        raise SystemExit("Nothing saved yet - run: python main.py once")
    num = lambda v, sign="": "-" if v is None else f"{v:{sign},.2f}"  # noqa: E731
    print(f"\nSaved at {payload['generated_at']}")
    for name, s in payload["sources"].items():
        print(f"  {name}: {s['items']} items, market {'open' if s['market_open'] else 'closed'}"
              + (f", ERROR {s['error']}" if s["error"] else ""))
    print(f"\n{'NAME':<28}{'EXPIRY':<12}{'STRIKE':>10} {'LTP':>12}{'CHNG':>11}{'%CHNG':>8}  STATUS")
    for i in payload["items"]:
        strike = f"{i['strike']:g} {i['option_type'] or ''}" if i["strike"] else ""
        print(f"{i['name']:<28}{i['expiry'] or '':<12}{strike:>10} {num(i['ltp']):>12}{num(i['change'], '+'):>11}"
              f"{num(i['pct_change'], '+'):>8}  {i['status']}")


def main():
    args = sys.argv[1:]
    open_pages = "--no-open" not in args
    args = [a for a in args if a != "--no-open"]
    command = args[0] if len(args) == 1 else ""
    if command not in ("start", "run", "once", "show"):
        raise SystemExit(__doc__)
    cfg = config.load()
    if command == "show":
        show(storage.load_latest(config.folder(cfg, "data_dir") / cfg["settings"]["project"]["latest_file"]))
        return
    set_up_logging(cfg)
    lock = only_one(cfg)                       # noqa: F841 - held until the program ends
    from runner import Runner
    runner = Runner(cfg)
    if command == "once":
        show(runner.round())
        return
    if command == "start":
        import server
        server.start(cfg, open_pages)
    logging.info("started - press Ctrl+C to stop")
    try:
        runner.forever()
    except KeyboardInterrupt:
        logging.info("stopped")


if __name__ == "__main__":
    main()
