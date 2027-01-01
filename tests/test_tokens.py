import unittest
from avito_manager.tokens import TokenCache

class TokenTests(unittest.TestCase):
    def test_reuses_valid_token(self):
        calls = []
        def fetch():
            calls.append(1)
            return "token", 100
        cache = TokenCache(fetch, clock=lambda: 0)
        self.assertEqual(cache.get(), "token")
        self.assertEqual(cache.get(), "token")
        self.assertEqual(len(calls), 1)

    def test_expired_token_replaced(self):
        now = [0]
        tokens = iter([("first", 100), ("second", 100)])
        cache = TokenCache(lambda: next(tokens), clock=lambda: now[0])
        self.assertEqual(cache.get(), "first")
        now[0] = 100
        self.assertEqual(cache.get(), "second")

    def test_invalid_token_rejected(self):
        cache = TokenCache(lambda: ("", 100))
        with self.assertRaises(ValueError):
            cache.get()
