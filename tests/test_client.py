import json
import unittest
from datetime import date
from avito_manager.auth import Credentials
from avito_manager.client import AvitoClient
from avito_manager.transport import ApiError, HttpResponse, TransportError, HttpsTransport

class FakeTransport:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.calls = []
    def request(self, method, path, headers, body):
        self.calls.append((method, path, headers, body))
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        return response

def response(data, status=200, headers=None):
    return HttpResponse(status, headers or {}, json.dumps(data).encode())

def token(value="test-token"):
    return response({"access_token": value, "expires_in": 86400, "token_type": "Bearer"})

def client(transport, sleep=lambda _: None):
    return AvitoClient(Credentials("test-id", "test-secret"), transport=transport, sleep=sleep)

class ClientTests(unittest.TestCase):
    def test_profile_and_items_reuse_token(self):
        t = FakeTransport(token(), response({"id": 42}), response({"resources": []}))
        c = client(t)
        self.assertEqual(c.profile()["id"], 42)
        self.assertEqual(c.listings()["resources"], [])
        self.assertEqual([x[:2] for x in t.calls], [
            ("POST", "/token"), ("GET", "/core/v1/accounts/self"),
            ("GET", "/core/v1/items?per_page=25&page=1&status=active")])
        self.assertIn(b"grant_type=client_credentials", t.calls[0][3])
        self.assertEqual(t.calls[1][2]["Authorization"], "Bearer test-token")
    def test_401_refreshes_once(self):
        t = FakeTransport(token(), response({}, 401), token("second"), response({"id": 42}))
        self.assertEqual(client(t).profile()["id"], 42)
        self.assertEqual(t.calls[-1][2]["Authorization"], "Bearer second")
    def test_repeat_401_stops(self):
        t = FakeTransport(token(), response({}, 401), token(), response({}, 401))
        with self.assertRaises(ApiError) as e:
            client(t).profile()
        self.assertEqual(e.exception.status, 401)
        self.assertEqual(len(t.calls), 4)
    def test_403_has_no_retry_or_response_body(self):
        t = FakeTransport(token(), response({"error": "test-secret"}, 403))
        with self.assertRaises(ApiError) as e:
            client(t).profile()
        self.assertEqual(e.exception.status, 403)
        self.assertNotIn("test-secret", str(e.exception))
        self.assertEqual(len(t.calls), 2)
    def test_429_honors_delay(self):
        delays = []
        t = FakeTransport(token(), response({}, 429, {"retry-after": "3"}), response({"id": 42}))
        self.assertEqual(client(t, delays.append).profile()["id"], 42)
        self.assertEqual(delays, [3])
    def test_long_retry_after_stops(self):
        t = FakeTransport(token(), response({}, 429, {"retry-after": "999"}))
        with self.assertRaises(ApiError):
            client(t).profile()
        self.assertEqual(len(t.calls), 2)
    def test_503_retries_are_bounded(self):
        t = FakeTransport(token(), response({}, 503), response({}, 503), response({}, 503))
        with self.assertRaises(ApiError):
            client(t).profile()
        self.assertEqual(len(t.calls), 4)
    def test_network_failure_retried(self):
        t = FakeTransport(token(), TransportError("network"), response({"id": 42}))
        self.assertEqual(client(t).profile()["id"], 42)
    def test_redirect_is_never_followed(self):
        t = FakeTransport(token(), response({}, 302, {"location": "https://example.org"}))
        with self.assertRaises(ApiError):
            client(t).profile()
        self.assertEqual(len(t.calls), 2)
    def test_malformed_json_rejected(self):
        t = FakeTransport(token(), HttpResponse(200, {}, b"not-json"))
        with self.assertRaises(TransportError):
            client(t).profile()
    def test_statistics_binds_authenticated_account(self):
        t = FakeTransport(token(), response({"id": 42}), response({"result": {"items": []}}))
        result = client(t).statistics([12], date(2026, 12, 1), date(2026, 12, 2))
        self.assertEqual(result["result"]["items"], [])
        self.assertEqual(t.calls[-1][:2], ("POST", "/stats/v1/accounts/42/items"))
        self.assertEqual(json.loads(t.calls[-1][3])["itemIds"], [12])
    def test_invalid_stats_input_rejected_before_network(self):
        t = FakeTransport()
        with self.assertRaises(ValueError):
            client(t).statistics([True], date(2026, 12, 1), date(2026, 12, 2))
        self.assertEqual(t.calls, [])
    def test_bad_listing_parameters_rejected(self):
        t = FakeTransport()
        with self.assertRaises(ValueError):
            client(t).listings(page=0)
        self.assertEqual(t.calls, [])
    def test_accounts_have_separate_tokens(self):
        a = FakeTransport(token("a"), response({"id": 1}))
        b = FakeTransport(token("b"), response({"id": 2}))
        self.assertEqual(client(a).profile()["id"], 1)
        self.assertEqual(client(b).profile()["id"], 2)
        self.assertNotEqual(a.calls[-1][2]["Authorization"], b.calls[-1][2]["Authorization"])
    def test_invalid_token_lifetime_rejected_without_leak(self):
        t = FakeTransport(response({"access_token":"test-secret","expires_in":0}))
        with self.assertRaises(TransportError) as e:
            client(t).profile()
        self.assertNotIn("test-secret", str(e.exception))

class TransportTests(unittest.TestCase):
    def test_write_and_external_destinations_denied_before_network(self):
        t = HttpsTransport()
        for method,path in [("POST","/core/v1/items"),("GET","https://example.org"),("GET","/core/v1/items/1/vas"),("GET","//example.org"),("DELETE","/core/v1/items")]:
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    t.request(method,path,{},None)
