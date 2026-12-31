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
8 minutes), `settlement` (NSE IX index with no live price), `no_price`.

**On the ticker:** old prices are grey, without a time. Price times and expiry dates are on the control panel ("Price times and
expiry dates"). Only the nearest NSE IX contract is shown; both can be changed under "Details".

**From Vritaant's control panel:** direction, repeat, card spacing, logo size, message, own order of the instruments (drag or arrows),
saved settings (`data/profiles.json`), refresh time, the Light look and WIPRO.

**Changing something on the control panel:** choose it, check the preview, then press **Apply** in that section (or "Apply all changes"
at the top). Undo goes back to what the ticker has now.

**Messages:** designs and the occasion buttons are in `config/display.toml` (`[message_styles]`, `[occasions]`).

**To do every year:** add the new holidays to `nse.toml` and `nseix.toml` (2027 is in). Muhurat trading timings go into
`special_hours` in the same files.

**Screen buttons on the control panel:** "Office wall" squeezes the picture (wall stretch 4.7) because the wall pulls it
sideways; it looks squashed on a laptop. "Normal screen" is for a monitor or TV. Card design and wall fit: Vritaant.

**Centring on the big screen:** click the ticker page, then press Up / Down to move it 1% at a time (saved by itself).
Press R to show or hide numbered lines (% of the screen height), to see which part of the picture the big screen shows.

**Looks:** "LED board" is the starting look (black). "White board" is the same on white. "Navy cards" is Vritaant's design.

**Branding:** NSE IX and GIFT NIFTY logos take turns after every 2 prices, with a thin line in NSE IX colours
along the bottom. Settings: `[logos]`, `[logos_between]` and `[brand_line]` in `config/display.toml`; pictures: `web/logos` (`_light` = for light looks).
