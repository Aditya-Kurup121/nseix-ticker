"""Small local web server for the ticker page and the control panel (Python's built-in http.server).

    /ticker   the scrolling display          /api/prices    data/latest.json
    /logos/   the logos named in config/display.toml
    /control  the control panel              /api/display   the ticker's look (GET, POST), /api/display/reset (POST)
                                      /api/profiles  settings saved under a name (POST)
"""
import json
import logging
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from common import config
from common.display import Display

log = logging.getLogger(__name__)
PAGES = {"/": "control.html", "/control": "control.html", "/ticker": "ticker.html"}
MAX_BODY = 1_000_000
LOGO_TYPES = {".png": "image/png", ".svg": "image/svg+xml", ".jpg": "image/jpeg", ".webp": "image/webp"}


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False                # on Windows, reuse would let two programs share the port


def make_server(cfg):
    d = cfg["display"]
    display = Display(cfg)
    latest = config.folder(cfg, "data_dir") / cfg["settings"]["project"]["latest_file"]
    logo_dir = config.ROOT / "web" / "logos"
    names = {i[k] for i in d["logos"].values() for k in ("file", "light")}
    logos = {"/logos/" + n: logo_dir / n for n in names}     # only these files are served
    # open tabs reload themselves when the program is restarted with changed pages
    version = max((config.ROOT / "web" / p).stat().st_mtime for p in PAGES.values())
    page_config = {**d["page"], "version": version, "message_styles": d["message_styles"],
                   "occasions": d["occasions"], "groups": d["groups"], "limits": d["limits"], "choices": d["choices"],
                   "presets": d["presets"], "screens": d["screens"], "logos": d["logos"], "logos_between": d["logos_between"], "brand_line": d["brand_line"],
                   "stale_after_minutes": cfg["settings"]["refresh"]["stale_after_minutes"]}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):          # no line per request in the log
            pass

        def _send(self, code, body, kind="application/json"):
            if not isinstance(body, bytes):
                body = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            try:
                self.wfile.write(body)
            except ConnectionError:            # the page was closed meanwhile
                pass

        def _ours(self):
            """Only pages of this server may talk to it (another website open in the browser must not)."""
            port = self.server.server_address[1]
            hosts = {f"{h}:{port}" for h in ("127.0.0.1", "localhost", d["server"]["host"])}
            origin = self.headers.get("Origin")
            return self.headers.get("Host") in hosts and (origin is None or origin.removeprefix("http://") in hosts)

        def do_GET(self):
            path = self.path.split("?")[0]
            if not self._ours():
                return self._send(403, {"error": "not allowed"})
            if path in PAGES:
                return self._send(200, (config.ROOT / "web" / PAGES[path]).read_bytes(), "text/html")
            if path in logos and logos[path].is_file():
                return self._send(200, logos[path].read_bytes(), LOGO_TYPES.get(logos[path].suffix.lower(), "image/png"))
            if path == "/api/display":
                return self._send(200, {"display": display.current, "config": page_config, "profiles": display.profiles})
            if path == "/api/prices":
                for _ in range(5):
                    try:
                        return self._send(200, latest.read_bytes())
                    except FileNotFoundError:
                        return self._send(503, {"error": "no prices collected yet"})
                    except PermissionError:    # being replaced at this instant
                        time.sleep(0.05)
                return self._send(503, {"error": "prices are being updated"})
            return self._send(404, {"error": "no such page"})

        def do_POST(self):
            size = self.headers.get("Content-Length", "")
            if not size.isdigit() or int(size) > MAX_BODY:
                return self._send(413, {"error": "too large"})
            body = self.rfile.read(int(size))              # read first: Windows drops the reply otherwise
            if not self._ours() or self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                return self._send(403, {"error": "not allowed"})
            try:
                if self.path == "/api/display":
                    display.save(json.loads(body))
                elif self.path == "/api/display/reset":
                    display.reset()
                elif self.path == "/api/profiles":
                    new = json.loads(body)
                    if not isinstance(new, dict):
                        raise ValueError("a name and settings are needed")
                    display.save_profile(new.get("name"), new.get("settings"))
                else:
                    return self._send(404, {"error": "no such page"})
            except ValueError as err:          # includes text that is not JSON
                return self._send(400, {"error": str(err)})
            except OSError as err:
                log.error("display settings not saved: %s", err)
                return self._send(500, {"error": "could not write into the data folder"})
            return self._send(200, {"display": display.current, "profiles": display.profiles})

    return Server((d["server"]["host"], d["server"]["port"]), Handler)


def start(cfg, open_pages=True):
    """Run the server in the background; the scraper keeps the main thread."""
    host, port = cfg["display"]["server"]["host"], cfg["display"]["server"]["port"]
    try:
        httpd = make_server(cfg)
    except OSError as err:
        raise SystemExit(f"Port {port} is in use by another program - change it in config/display.toml ({err})")
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://{host}:{httpd.server_address[1]}"
    log.info("ticker: %s/ticker   control panel: %s/control", base, base)
    if open_pages:
        for page in cfg["display"]["server"]["open_pages"]:
            webbrowser.open(base + page)
    return httpd
