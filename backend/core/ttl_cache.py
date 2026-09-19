"""A small time-boxed cache for LLM results.

Two services call a model during a single analysis, and a user who tweaks one
line of their resume and re-runs sends nearly the same request again a minute
later. On a 50-request daily allowance that arithmetic decides whether the
feature works at all, so both services cache, and they cache the same way —
this module exists so "the same way" is a fact rather than an intention.

Deliberately not an LRU: entries are keyed by document content, so the useful
eviction rule is age, not recency of use. A resume from an hour ago is stale
because the user has edited it, not because other people have analysed theirs.
"""
from __future__ import annotations

import hashlib
import time
from typing import Generic, TypeVar

T = TypeVar("T")


def cache_key(*parts: str | None) -> str:
    """A content hash over the inputs that decide the answer.

    Hashed rather than stored verbatim because the parts are resume and job
    description text: the key ends up in log lines and in memory dumps, and
    neither should carry someone's employment history.
    """
    joined = "|||".join((part or "").strip() for part in parts)
    return hashlib.sha256(joined.encode()).hexdigest()


class TTLCache(Generic[T]):
    """Content-keyed cache where entries expire by age."""

    def __init__(self, ttl_s: float, max_entries: int) -> None:
        self.ttl_s = ttl_s
        self.max_entries = max_entries
        #: key -> (stored_at, value). Public so tests can age an entry without
        #: sleeping through the TTL.
        self.store: dict[str, tuple[float, T]] = {}

    def get(self, key: str) -> T | None:
        entry = self.store.get(key)
        if entry is None:
            return None
        stored_at, value = entry
        if time.time() - stored_at < self.ttl_s:
            return value
        del self.store[key]
        return None

    def set(self, key: str, value: T) -> None:
        now = time.time()
        if len(self.store) > self.max_entries:
            for stale in [k for k, (ts, _) in self.store.items() if now - ts >= self.ttl_s]:
                del self.store[stale]
            if len(self.store) > self.max_entries:
                # Nothing expired and the cap is still exceeded. Dropping
                # everything is crude, but the alternative — tracking use order
                # — buys little for a cache whose entries are one analysis each.
                self.store.clear()
        self.store[key] = (now, value)

    def clear(self) -> None:
        self.store.clear()

    def __len__(self) -> int:
        return len(self.store)
