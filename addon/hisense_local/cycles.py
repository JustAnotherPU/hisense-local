"""Finished cycles, kept in /data/cycles.json, oldest first.

A file that cannot be read is left alone: the history then lives in memory only until the
owner fixes or removes it, so a bad read never wipes the saved cycles.
"""
import json
import logging

from . import session as sessionlib

log = logging.getLogger("cycles")

MAX_RECORDS = 500
DRUM_CLEAN = 6  # Selected_program_ID of "Drum clean" in catalog.PROGRAMS


class Store:
    def __init__(self, path=None):
        self.path, self.records, self.writable = path, [], path is not None
        if path is None:
            return
        try:
            with open(path) as fh:
                data = json.load(fh)
            if not (isinstance(data, list) and all(isinstance(r, dict) for r in data)):
                raise ValueError("not a list of cycles")
            self.records = data[-MAX_RECORDS:]
        except FileNotFoundError:
            pass
        except (OSError, ValueError, RecursionError) as exc:
            log.error("cycles.json is unreadable (%s): new cycles are kept in memory only, "
                      "fix or remove the file to save them again", type(exc).__name__)
            self.writable = False

    def add(self, record):
        self.records = (self.records + [record])[-MAX_RECORDS:]
        if not self.writable:
            return
        try:
            sessionlib.write_private(self.path, self.records)
        except OSError as exc:
            log.error("cycles.json not written (%s)", type(exc).__name__)

    def since_drum_clean(self):
        """Cycles finished after the last drum clean (all of them when none is stored)."""
        count = 0
        for record in reversed(self.records):
            if record.get("program_id") == DRUM_CLEAN:
                break
            count += 1
        return count

    def last(self):
        return self.records[-1] if self.records else None
