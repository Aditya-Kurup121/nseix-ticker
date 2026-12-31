"""Writes data/latest.json (for the ticker page) and data/history/<date>.csv (for checking)."""
import csv
import json
import logging
import os
import time

from common.items import FIELDS

log = logging.getLogger(__name__)


def save_latest(path, payload):
    """Write to a temporary file, then swap it in, so the ticker never reads a half-written file."""
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    for attempt in range(10):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:                # Windows: another program is reading the file at this instant
            time.sleep(0.1 * (attempt + 1))
    log.error("%s is locked by another program - not updated this round", path.name)


def load_latest(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as err:
        log.warning("%s could not be read (%s) - starting fresh", path.name, err)
        return None


def append_history(folder, day, rows):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{day.isoformat()}.csv"
    try:
        new = not path.exists() or path.stat().st_size == 0
        with open(path, "a", newline="", encoding="utf-8-sig" if new else "utf-8") as fh:
            writer = csv.DictWriter(fh, FIELDS, extrasaction="ignore")
            if new:
                writer.writeheader()
            writer.writerows(rows)
    except PermissionError:
        log.error("%s is open in another program (Excel?) - this minute was not added to it", path.name)
