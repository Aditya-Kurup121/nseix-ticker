"""The ticker's look: defaults from config/display.toml, changes from the control panel in data/display.json."""
import copy
import json
import logging
import re
import threading

from common import config, storage

log = logging.getLogger(__name__)
COLOR = re.compile(r"#[0-9a-fA-F]{6}")


class Display:
    def __init__(self, cfg):
        self.cfg = cfg["display"]
        self.path = config.folder(cfg, "data_dir") / "display.json"
        self.lock = threading.Lock()
        self.current = self._read()
        self.profiles_path = self.path.with_name("profiles.json")
        saved = storage.load_latest(self.profiles_path)
        self.profiles = saved if isinstance(saved, dict) else {}       # {name: settings}, saved on the control panel

    def defaults(self):
        out = copy.deepcopy(self.cfg["defaults"])
        out["groups"] = [{"id": g["id"], "on": g["on"], "line": g["line"]} for g in self.cfg["groups"]]
        return out

    def _read(self):
        """Saved settings on top of the defaults. A setting that is no longer valid goes back to its default."""
        out = self.defaults()
        saved = storage.load_latest(self.path)
        if not isinstance(saved, dict):
            return out
        if isinstance(saved.get("groups"), list):          # groups added to / removed from the config since
            known = {g["id"]: g for g in out["groups"]}
            kept = [{**known[g["id"]], **g} for g in saved["groups"] if isinstance(g, dict) and g.get("id") in known]
            ids = {g["id"] for g in kept}
            saved["groups"] = kept + [g for g in out["groups"] if g["id"] not in ids]
        for key in out:
            if key in saved:
                try:
                    out = self.check({**out, key: saved[key]})
                except ValueError as err:
                    log.warning("display.json: %s - using the default", err)
        return out

    def check(self, new):
        """Returns the settings if every value is allowed, else raises ValueError saying what is wrong."""
        base = self.defaults()
        if not isinstance(new, dict) or set(new) != set(base):
            raise ValueError("settings are incomplete or have unknown names")
        for key, default in base.items():
            value = new[key]
            if key in self.cfg["limits"]:
                low, high = self.cfg["limits"][key]
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
                    raise ValueError(f"{key} must be a number from {low} to {high}")
            elif key in self.cfg["choices"]:
                if value not in self.cfg["choices"][key]:
                    raise ValueError(f"{key} must be one of {self.cfg['choices'][key]}")
            elif isinstance(default, bool):
                if not isinstance(value, bool):
                    raise ValueError(f"{key} must be on or off")
        colors = new["colors"]
        if not isinstance(colors, dict) or set(colors) != set(base["colors"]) \
                or not all(isinstance(c, str) and COLOR.fullmatch(c) for c in colors.values()):
            raise ValueError("colours must look like #1a2b3c")
        groups = new["groups"]
        if not isinstance(groups, list) or not all(
                isinstance(g, dict) and set(g) == {"id", "on", "line"} and isinstance(g["id"], str)
                and isinstance(g["on"], bool) and g["line"] in (1, 2)
                for g in groups) or sorted(g["id"] for g in groups) != sorted(g["id"] for g in base["groups"]):
            raise ValueError("the list of groups is not complete")
        for key in ("hidden", "order"):
            if not isinstance(new[key], list) or len(new[key]) > 5000 \
                    or not all(isinstance(k, str) and len(k) < 200 for k in new[key]):
                raise ValueError(f"the list of instruments ({key}) is not valid")
        if not isinstance(new["message"], str) or len(new["message"]) > 200:
            raise ValueError("the message can have up to 200 characters")
        if not isinstance(new["message_color"], str) or not COLOR.fullmatch(new["message_color"]):
            raise ValueError("colours must look like #1a2b3c")
        return new

    def save(self, new):
        with self.lock:
            storage.save_latest(self.path, self.check(new))
            self.current = new

    def save_profile(self, name, settings):
        """Keep these settings under a name; settings = None deletes it."""
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 50:
            raise ValueError("the name must have 1 to 50 characters")
        with self.lock:
            new = {k: v for k, v in self.profiles.items() if k != name.strip()}
            if settings is not None:
                if len(new) >= 50:
                    raise ValueError("there are already 50 saved settings - delete one first")
                new[name.strip()] = self.check(settings)
            storage.save_latest(self.profiles_path, new)
            self.profiles = new

    def reset(self):
        """Delete the saved changes, so config/display.toml decides again."""
        with self.lock:
            self.path.unlink(missing_ok=True)
            self.current = self.defaults()
