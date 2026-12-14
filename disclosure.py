"""Disclosure advances only on new real inbound messages, never on reads."""

import hashlib
import math
import random
import time
from collections import OrderedDict


class Clarity:
    def __init__(self):
        self.rows = OrderedDict()
        self.seen = OrderedDict()

    def value(self, key, config, now=None):
        now = time.monotonic() if now is None else now
        row = self.rows.get(key)
        if not row or now - row[1] >= config.clarity_ttl_minutes * 60:
            return 0.0
        return row[0] * math.exp2(-max(0, now - row[1]) / (config.half_life_minutes * 60))

    def prune(self, config):
        cutoff = time.monotonic() - config.clarity_ttl_minutes * 60
        for key, (_, updated) in list(self.rows.items()):
            if updated <= cutoff:
                del self.rows[key]
        while len(self.rows) > config.max_clarity_entries:
            self.rows.popitem(last=False)
        for pair in list(self.seen):
            if pair[1] not in self.rows:
                del self.seen[pair]
        while len(self.seen) > config.max_seen_messages:
            self.seen.popitem(last=False)

    @staticmethod
    def fingerprints(entries):
        return {
            entry.key: hashlib.sha256(entry.value.encode()).hexdigest()
            for entry in entries
            if entry.disclosure == "shy" and entry.visibility != "private"
        }

    def dump(self, config, entries):
        self.prune(config)
        fingerprints = self.fingerprints(entries)
        offset = time.time() - time.monotonic()
        return {
            "rows": [
                {
                    "key": list(key),
                    "value": value,
                    "updated": updated + offset,
                    "expires": updated + offset + config.clarity_ttl_minutes * 60,
                    "fingerprint": fingerprints[key[2]],
                }
                for key, (value, updated) in self.rows.items()
                if key[2] in fingerprints
            ],
            "seen": [[message_id, list(key)] for message_id, key in self.seen if key[2] in fingerprints],
        }

    @classmethod
    def restore(cls, data, config, entries):
        state = cls()
        if not isinstance(data, dict):
            return state
        fingerprints = cls.fingerprints(entries)
        wall, monotonic = time.time(), time.monotonic()
        for row in data.get("rows") or []:
            if not isinstance(row, dict):
                continue
            key = row.get("key")
            if not isinstance(key, list) or len(key) != 3 or not all(isinstance(part, str) for part in key):
                continue
            if key[2] not in fingerprints or row.get("fingerprint") != fingerprints[key[2]]:
                continue
            value, updated, expires = row.get("value"), row.get("updated"), row.get("expires")
            if not all(type(number) in (float, int) for number in (value, updated, expires)):
                continue
            if (
                0 < value <= 1
                and 0 < updated <= wall < expires
                and wall - updated < config.clarity_ttl_minutes * 60
            ):
                state.rows[tuple(key)] = (value, monotonic - (wall - updated))
        for pair in data.get("seen") or []:
            if not isinstance(pair, list) or len(pair) != 2:
                continue
            message_id, key = pair
            if (
                isinstance(message_id, str)
                and isinstance(key, list)
                and all(isinstance(part, str) for part in key)
                and tuple(key) in state.rows
            ):
                state.seen[(message_id, tuple(key))] = True
        state.prune(config)
        return state

    def advance(self, key, message_id, resistance, multiplier, config, now=None):
        if not message_id or (message_id, key) in self.seen:
            return False
        now = time.monotonic() if now is None else now
        value = self.value(key, config, now)
        gain = max(0, config.shy_increment + random.uniform(-config.shy_jitter, config.shy_jitter))
        gain *= getattr(config, f"resistance_{resistance}") * multiplier
        self.rows[key] = (min(1.0, value + gain * (1 - value * 0.5)), now)
        self.rows.move_to_end(key)
        self.seen[(message_id, key)] = True
        while len(self.rows) > config.max_clarity_entries:
            self.rows.popitem(last=False)
        while len(self.seen) > config.max_seen_messages:
            self.seen.popitem(last=False)
        return True
