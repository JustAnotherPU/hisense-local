"""Start gate: quiet hours and an inhibit flag, checked before a start or resume is replayed.

Only commands sent through this add-on pass here. A start pressed on the washer itself, or sent
from the phone app while learn mode relays to the cloud, never reaches the gate.
"""
import datetime
import logging
import os
import re
import time
import zoneinfo

log = logging.getLogger("gate")

GATED = ("Actions=2", "Remote_hold=0")  # start and resume; stop and pause are never held back
SPAN = re.compile(r"([01]\d|2[0-3]):([0-5]\d)-([01]\d|2[0-3]):([0-5]\d)")
ON, OFF = ("on", "1", "true"), ("off", "0", "false", "")
_FROM_TZ = object()


def parse_quiet(text):
    """'22:00-07:00' -> (start, end) in minutes after midnight; None when empty."""
    text = (text or "").replace(" ", "")
    if not text:
        return None
    match = SPAN.fullmatch(text)
    if not match:
        raise ValueError("expected HH:MM-HH:MM")
    h1, m1, h2, m2 = map(int, match.groups())
    span = (h1 * 60 + m1, h2 * 60 + m2)
    if span[0] == span[1]:
        raise ValueError("empty span")
    return span


def in_span(minute, span):
    start, end = span
    return start <= minute < end if start < end else (minute >= start or minute < end)


def zone_from_env():
    """The zone the Supervisor passes in TZ, or None when it is missing or unknown here."""
    name = os.environ.get("TZ")
    if not name:
        return None
    try:
        return zoneinfo.ZoneInfo(name)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError, OSError):
        return None


class Gate:
    def __init__(self, quiet_hours="", zone=_FROM_TZ, clock=time.time):
        self.inhibit, self.clock = False, clock
        try:
            self.span = parse_quiet(quiet_hours)
        except ValueError:
            log.warning("quiet_hours %.20r is not HH:MM-HH:MM: quiet hours are off", quiet_hours)
            self.span = None
        self.zone = zone_from_env() if zone is _FROM_TZ else zone
        if self.span and self.zone is None:
            log.warning("no usable time zone (TZ=%.40r): quiet hours are off, starts are not held back",
                        os.environ.get("TZ"))

    def set_inhibit(self, payload):
        word = payload.strip().lower()
        if word in ON or word in OFF:
            self.inhibit = word in ON
            log.info("inhibit %s", "on" if self.inhibit else "off")
        else:
            log.warning("inhibit payload %.20r is not on/off: kept %s", payload, "on" if self.inhibit else "off")

    def quiet_at(self, ts):
        if not self.span or self.zone is None:
            return False
        when = datetime.datetime.fromtimestamp(ts, self.zone)
        return in_span(when.hour * 60 + when.minute, self.span)

    def refusal(self, label, delay_hours=0):
        """None to let the command through, or the result to publish instead."""
        if label not in GATED:
            return None
        if self.inhibit:
            return "refused inhibit"
        # shortcut: a delayed start is judged at the moment it would begin, not over its whole run
        if self.quiet_at(self.clock() + delay_hours * 3600):
            return "refused quiet hours"
        return None

    def state(self):
        span = self.span and "%02d:%02d-%02d:%02d" % (*divmod(self.span[0], 60), *divmod(self.span[1], 60))
        return {"quiet_hours": span or None, "time_zone": None if self.zone is None else str(self.zone),
                "quiet_now": self.quiet_at(self.clock()), "inhibit": self.inhibit}
