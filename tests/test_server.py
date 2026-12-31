"""Offline tests of the local server and the saved display settings."""
import copy
import json
import tempfile
import threading
import unittest
from pathlib import Path

import requests

import server
from common import config
from common.display import Display


class ServerTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.cfg = copy.deepcopy(config.load())
        self.cfg["settings"]["project"]["data_dir"] = tmp.name
        self.cfg["display"]["server"]["port"] = 0            # any free port
        self.httpd = server.make_server(self.cfg)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def look(self):
        return requests.get(self.url + "/api/display", timeout=5).json()["display"]

    def test_pages_and_prices(self):
        for page in ("/ticker", "/control"):
            self.assertEqual(requests.get(self.url + page, timeout=5).status_code, 200)
        self.assertEqual(requests.get(self.url + "/api/prices", timeout=5).status_code, 503)
        (self.folder / "latest.json").write_text('{"items": []}')
        self.assertEqual(requests.get(self.url + "/api/prices", timeout=5).json(), {"items": []})
        self.assertEqual(requests.get(self.url + "/../config/nse.toml", timeout=5).status_code, 404)

    def test_change_is_saved_and_survives_a_restart(self):
        new = {**self.look(), "cross_seconds": 40, "hidden": ["nse|stocks|TCS"]}
        new["groups"].reverse()
        self.assertEqual(requests.post(self.url + "/api/display", json=new, timeout=5).status_code, 200)
        self.assertEqual(self.look(), new)
        self.assertEqual(Display(self.cfg).current, new)
        requests.post(self.url + "/api/display/reset", json={}, timeout=5)
        self.assertEqual(self.look()["cross_seconds"], self.cfg["display"]["defaults"]["cross_seconds"])
        self.assertFalse((self.folder / "display.json").exists())

    def test_wrong_values_are_refused(self):
        good = self.look()
        for bad in ({"cross_seconds": 0}, {"font": "x"}, {"paused": "no"}, {"groups": []}, {"hidden": [1]},
                    {"colors": {**good["colors"], "up": "red;}"}}, {"extra": 1}, {"order": [1]}, {"message": "x" * 201}, {"message_color": "red"},
                    {"direction": "up"}, {"message_position": "top"}, {"message_every": 0}, {"message_style": "x"}, {"gap": -1}, {"loop": 1}, {"stretch": 0}, {"change_shown": "none"},
                    {"groups": [{**g, "line": 3} for g in good["groups"]]}):
            r = requests.post(self.url + "/api/display", json={**good, **bad}, timeout=5)
            self.assertEqual(r.status_code, 400, bad)
        self.assertEqual(requests.post(self.url + "/api/display", data="{", timeout=5,
                                       headers={"Content-Type": "application/json"}).status_code, 400)
        self.assertEqual(self.look(), good)

    def test_message_designs_and_occasions(self):
        d = self.cfg["display"]
        self.assertEqual(d["choices"]["message_style"], ["nseix", "plain", *[s for s in d["message_styles"] if s != "nseix"]])
        for name, occasion in d["occasions"].items():
            new = {**self.look(), **occasion}
            self.assertEqual(requests.post(self.url + "/api/display", json=new, timeout=5).status_code, 200, name)

    def test_settings_saved_under_a_name(self):
        def post(**body):
            return requests.post(self.url + "/api/profiles", json=body, timeout=5)
        look = {**self.look(), "message": "Welcome", "order": ["nse|stocks|TCS"]}
        self.assertEqual(post(name=" Event ", settings=look).json()["profiles"], {"Event": look})
        self.assertEqual(Display(self.cfg).profiles, {"Event": look})                 # survives a restart
        self.assertEqual(self.look()["message"], "")                                  # the ticker itself has not changed
        for bad in ({"name": "", "settings": look}, {"name": "x", "settings": {"font": "Arial"}}, {"settings": look}):
            self.assertEqual(post(**bad).status_code, 400, bad)
        self.assertEqual(post(name="Event", settings=None).json()["profiles"], {})

    def test_other_websites_are_refused(self):
        good = self.look()
        for headers in ({"Origin": "https://example.com"}, {"Host": "example.com"}):
            r = requests.post(self.url + "/api/display", json=good, headers=headers, timeout=5)
            self.assertEqual(r.status_code, 403)

    def test_old_settings_file_with_a_missing_group_and_a_bad_value(self):
        (self.folder / "display.json").write_text(json.dumps(
            {"groups": [{"id": "nse_stocks", "on": False}, {"id": "gone", "on": True}], "font": "Old", "text_size": 50}))
        got = Display(self.cfg).current
        self.assertEqual(got["groups"][0], {"id": "nse_stocks", "on": False, "line": 2})
        self.assertEqual((len(got["groups"]), got["font"], got["text_size"]),
                         (len(self.cfg["display"]["groups"]), self.cfg["display"]["defaults"]["font"], 50))

    def test_only_listed_logos_are_served(self):
        self.assertEqual(requests.get(self.url + "/logos/nseix.png", timeout=5).status_code, 200)
        logos = self.cfg["display"]["logos"]
        self.assertTrue(set(self.cfg["display"]["logos_between"]["order"]) <= set(logos))
        for logo in logos.values():
            for name in (logo["file"], logo["light"]):
                self.assertEqual(requests.get(self.url + "/logos/" + name, timeout=5).status_code, 200, name)
        for path in ("/logos/nse.png", "/logos/../ticker.html", "/logos/%2e%2e/%2e%2e/main.py"):
            self.assertEqual(requests.get(self.url + path, timeout=5).status_code, 404, path)

    def test_every_button_gives_allowed_settings(self):
        d = Display(self.cfg)
        for change in [*self.cfg["display"]["screens"].values(), *self.cfg["display"]["presets"].values()]:
            d.check({**d.defaults(), **change})


if __name__ == "__main__":
    unittest.main()
