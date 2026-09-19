"""The cache both LLM services now share."""
import time

from core.ttl_cache import TTLCache, cache_key


class TestKeys:
    def test_the_same_content_is_the_same_key(self):
        assert cache_key("resume", "jd") == cache_key("resume", "jd")

    def test_surrounding_whitespace_does_not_matter(self):
        assert cache_key("  resume\n", "jd ") == cache_key("resume", "jd")

    def test_the_parts_cannot_be_transposed(self):
        """Without a separator, ('ab', 'c') and ('a', 'bc') would collide."""
        assert cache_key("ab", "c") != cache_key("a", "bc")

    def test_the_document_is_not_in_the_key(self):
        """Keys reach log lines and memory dumps; employment history should not."""
        key = cache_key("Senior engineer at Acme, 2019-2024")
        assert "Acme" not in key
        assert len(key) == 64


class TestExpiry:
    def test_a_fresh_entry_is_returned(self):
        cache: TTLCache[str] = TTLCache(ttl_s=60, max_entries=10)
        cache.set("k", "value")
        assert cache.get("k") == "value"

    def test_a_missing_entry_is_none(self):
        assert TTLCache(ttl_s=60, max_entries=10).get("nothing") is None

    def test_an_aged_entry_is_dropped(self):
        cache: TTLCache[str] = TTLCache(ttl_s=60, max_entries=10)
        cache.set("k", "value")
        cache.store["k"] = (time.time() - 61, "value")

        assert cache.get("k") is None
        assert len(cache) == 0, "an expired read should not leave the entry behind"


class TestCapacity:
    def test_expired_entries_are_reclaimed_first(self):
        cache: TTLCache[int] = TTLCache(ttl_s=60, max_entries=2)
        for i in range(3):
            cache.set(str(i), i)
        for key in ("0", "1"):
            stored_at, value = cache.store[key]
            cache.store[key] = (stored_at - 61, value)

        cache.set("fresh", 99)

        assert cache.get("2") == 2, "a live entry was evicted while stale ones remained"
        assert cache.get("fresh") == 99

    def test_the_cap_is_enforced_even_when_nothing_has_expired(self):
        cache: TTLCache[int] = TTLCache(ttl_s=600, max_entries=2)
        for i in range(5):
            cache.set(str(i), i)

        assert len(cache) <= 3, "an unbounded cache is a memory leak with a TTL"
        assert cache.get("4") == 4, "the entry just written must survive"
