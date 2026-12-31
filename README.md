# Office ticker

Collects prices every minute, shows them on a scrolling ticker page, and has a control panel for the ticker.

Double-click `start_ticker.bat` and keep its window open. Two pages open in the browser:
- Control panel: http://127.0.0.1:8765/control
- Ticker: http://127.0.0.1:8765/ticker (move it to the big screen, then double-click it for full screen)

Ticker Control and Ticker Display share settings through local storage. Open both in the same browser profile using the same host and port. Saved defaults and custom profiles are separate for each layout. The collector writes prices to the local data folder. Refresh on the panel controls how often the browser reads the collected prices.

| Command | What it does |
|---|---|
| `start_ticker.bat` or `python main.py start` | collect prices and show both pages; Ctrl+C stops it |
| `python main.py run` | only collect prices, no pages |
| `python main.py once` | collect one time and show the prices |
| `python main.py show` | show the saved prices |
| `python -m unittest` | offline tests |

Needs Python 3.11+ and `requests`. All settings are in `config/`: `settings.toml` (timing, folders), `nse.toml`
(indices + stocks from NSE's official MCP), `nseix.toml` (NSE IX contracts).

**Status of each price:** `live`, `closed` (market closed, last price), `stale` (market open but no newer price for
5 minutes), `settlement` (NSE IX index with no live price), `no_price`.

**To do every year:** add the new holidays to `nse.toml` and `nseix.toml` (2027 is in). Muhurat trading timings go into
`special_hours` in the same files.

**Wall settings:** In Playback, set Wall stretch to 5.6 for the office wall or 1 for an ordinary monitor. The other wall defaults are single line, 33 seconds per crossing, 14% band height, 42% text, 61% centre and Arial. Double-click the ticker to toggle full screen. Up and Down move it vertically. R toggles the alignment ruler.

**Selection:** Choose and order instruments in Ticker Control. The NSE IX logo appears once after the selected list. Display settings control the logo size and spacing.

The Windows batch file starts both the server and collector. The legacy command `node "NSE TICKER/server.cjs"` starts the same Python application without opening browser tabs.
