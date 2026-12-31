"""Local cache regression tests. No Redis connection or external data."""
import unittest
from unittest.mock import Mock, patch

from backend import cache_manager as cache


class CacheSecurityTests(unittest.TestCase):
    def setUp(self):
        with patch.object(cache.RedisCache, "_connect"):
            self.manager = cache.CacheManager()
        self.store = Mock()
        self.store.delete.return_value = 1
        self.manager._redis._redis = self.store

    def test_json_round_trip_and_ttl(self):
        value = {"demo": [None, True, 42, "Zulu"]}
        self.manager.set("entry", value, ttl=27)
        key, ttl, payload = self.store.setex.call_args.args
        self.assertEqual((key, ttl), (cache.CACHE_PREFIX + "entry", 27))
        self.store.get.return_value = payload
        self.assertEqual(self.manager.get("entry"), (True, value))
        self.assertEqual(self.manager.health()["redis"]["hits"], 1)

    def test_non_json_is_a_miss_and_never_a_hit(self):
        for raw in (b"invalid", bytes([255]), b""):
            with self.subTest(raw=raw):
                self.store.get.return_value = raw
                self.assertEqual(self.manager.get("bad"), (False, None))
        counters = self.manager.health()["redis"]
        self.assertEqual((counters["hits"], counters["misses"]), (0, 3))

    def test_invalid_redis_entry_falls_back_to_memory(self):
        self.manager._memory.set("entry", {"safe": 1})
        self.store.get.return_value = b"invalid"
        self.assertEqual(self.manager.get("entry"), (True, {"safe": 1}))
        self.store.setex.assert_called_once()

    def test_values_with_unsupported_keys_stay_in_memory(self):
        value = {("a", "b"): 1}
        self.manager.set("entry", value)
        self.store.setex.assert_not_called()
        self.store.get.return_value = None
        self.assertEqual(self.manager.get("entry"), (True, value))

    def test_hashes_are_full_length_and_order_independent(self):
        key = cache._generate_cache_key("demo", "prefix", 1, a=2, b=3)
        self.assertRegex(key, r"^prefix:[0-9a-f]{64}:[0-9a-f]{64}$")
        self.assertEqual(key, cache._generate_cache_key("demo", "prefix", 1, b=3, a=2))
        self.assertNotEqual(key, cache._generate_cache_key("demo", "prefix", 2, a=2, b=3))

    def test_invalidation_matches_new_key_format(self):
        with patch.object(cache, "_cache_manager", self.manager):
            key = cache._generate_cache_key("demo", "prefix", a=2)
            self.manager.set(key, "cached")
            cache.invalidate_cache("prefix", a=2)
            self.store.delete.assert_called_once_with(cache.CACHE_PREFIX + key)
            self.assertEqual(self.manager._memory.get(key), (False, None))
            self.assertEqual(self.manager.health()["redis"]["errors"], 0)
