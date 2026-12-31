# Office ticker

Collects prices every minute, shows them on a scrolling ticker page, and has a control panel for the ticker.

Double-click `start_ticker.bat` and keep its window open. Two pages open in the browser:
- Control panel: http://127.0.0.1:8790/control
- Ticker: http://127.0.0.1:8790/ticker (move it to the big screen, then double-click it for full screen)

Control panel changes are saved in `data/display.json`; the starting look is in `config/display.toml`.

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

**Screen buttons on the control panel:** "Office wall" squeezes the picture (wall stretch 5.6) because the wall pulls it
sideways; it looks squashed on a laptop. "Normal screen" is for a monitor or TV. Card design and wall fit: Vritaant.

**Centring on the big screen:** click the ticker page, then press Up / Down to move it 1% at a time (saved by itself).
Press R to show or hide numbered lines (% of the screen height), to see which part of the picture the big screen shows.

**Looks:** the control panel's "LED board" button is the starting look (black band, two rows per price). "Navy cards" is Vritaant's design.
