"""Is a market open? Hours, weekdays and holidays come from [hours] in config/nse.toml and config/nseix.toml."""
from datetime import datetime, time, timedelta


def sessions_on(hours, day):
    """The sessions that start on this day: special hours first, none on a holiday or weekend, else the usual ones."""
    iso = day.isoformat()
    if iso in hours["special_hours"]:
        return hours["special_hours"][iso]
    return hours["sessions"] if day.weekday() in hours["weekdays"] and iso not in hours["holidays"] else []


def is_open(hours, now, grace=False):
    """True while a session runs. grace=True also counts the after_close_minutes that follow it.

    A session that ends before it starts (16:05 - 02:45) runs past midnight and belongs to the day it started.
    """
    extra = timedelta(minutes=hours["after_close_minutes"] if grace else 0)
    for day in (now.date(), now.date() - timedelta(days=1)):
        for s in sessions_on(hours, day):
            start = datetime.combine(day, time.fromisoformat(s["start"]), now.tzinfo)
            end = datetime.combine(day, time.fromisoformat(s["end"]), now.tzinfo)
            if end <= start:
                end += timedelta(days=1)
            if start <= now < end + extra:
                return True
    return False
