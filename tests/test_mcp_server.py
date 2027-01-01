import os
import time
import unittest
from unittest.mock import patch

import httpx
from starlette.testclient import TestClient

from avito_manager.mcp_server import OwnerVerifier, app_from_env, build_server, SCOPE

ISSUER = "https://issuer.example"
RESOURCE = "https://mcp.example/mcp"
HEADERS = {"Authorization": "Bearer synthetic-owner", "Accept": "application/json, text/event-stream",
           "MCP-Protocol-Version": "2025-11-25"}

class FakeAvito:
    def __init__(self):
        self.calls = []
    def authenticate(self):
        self.calls.append("auth")
    def profile(self):
        self.calls.append("profile")
        return {"id": 99, "phone": "private-profile"}
    def listings(self, **kwargs):
        self.calls.append("list")
        return {"resources": [{"id": 7, "title": "Synthetic", "status": "active",
                                "phone": "private-phone", "description": "private-description"}]}
    def statistics(self, ids, start, end):
        self.calls.append("stats")
        return {"result": {"items": [{"itemId": 7, "stats": [
            {"date": end.isoformat(), "uniqViews": 12, "uniqContacts": 2, "uniqFavorites": 0}]}]}}

class MCPTests(unittest.TestCase):
    def setUp(self):
        self.payload = {"active": True, "iss": ISSUER, "sub": "owner",
                        "aud": RESOURCE, "exp": int(time.time())+600,
                        "scope": SCOPE, "client_id": "chatgpt-test"}
        self.status = 200
        self.avito = FakeAvito()
        def introspection(request):
            if b"token=synthetic-owner" not in request.content:
                return httpx.Response(200, json={"active": False})
            return httpx.Response(self.status, json=self.payload)
        verifier = OwnerVerifier(issuer=ISSUER, resource=RESOURCE,
            endpoint=ISSUER+"/introspect", client_id="synthetic-client",
            secret="synthetic-secret", subject="owner",
            transport=httpx.MockTransport(introspection))
        self.http = TestClient(build_server(self.avito, verifier, issuer=ISSUER,
                                             resource=RESOURCE), base_url="https://mcp.example")
        self.http.__enter__()
        self.addCleanup(self.http.__exit__, None, None, None)

    def rpc(self, method, params=None, headers=HEADERS):
        body = {"jsonrpc": "2.0", "id": 1, "method": method}
        if params is not None:
            body["params"] = params
        return self.http.post("/mcp", headers=headers, json=body)

    def tool(self, name, args=None):
        response = self.rpc("tools/call", {"name": name, "arguments": args or {}})
        self.assertEqual(response.status_code, 200)
        return response.json()["result"]

    def test_health_public_no_account(self):
        response = self.http.get("/healthz")
        self.assertEqual(response.json(), {"status": "ok"})
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(self.avito.calls, [])

    def test_metadata(self):
        r = self.http.get("/.well-known/oauth-protected-resource/mcp")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["resource"], RESOURCE)
        self.assertEqual(r.json()["authorization_servers"], [ISSUER+"/"])

    def test_unauthenticated(self):
        r = self.rpc("tools/list", headers={"Accept": HEADERS["Accept"]})
        self.assertEqual(r.status_code, 401)
        self.assertIn("resource_metadata", r.headers["www-authenticate"])
        self.assertEqual(self.avito.calls, [])

    def test_wrong_token(self):
        r = self.rpc("tools/list", headers={**HEADERS, "Authorization": "Bearer wrong"})
        self.assertEqual(r.status_code, 401)

    def test_wrong_owner_audience_scope_issuer_expiry(self):
        original = self.payload.copy()
        for key, bad in [("sub", "other"), ("aud", "https://other.example"),
                         ("scope", "other"), ("iss", "https://other.example"),
                         ("exp", 0), ("active", False), ("exp", True)]:
            with self.subTest(key=key):
                self.payload = {**original, key: bad}
                self.assertEqual(self.rpc("tools/list").status_code, 401)
        self.assertEqual(self.avito.calls, [])

    def test_introspection_outage(self):
        self.status = 503
        self.assertEqual(self.rpc("tools/list").status_code, 401)
        self.assertEqual(self.avito.calls, [])

    def test_origin_and_host_rejected(self):
        for extra in [{"Origin": "https://attacker.example"}, {"Host": "wrong.example"}]:
            with self.subTest(extra=extra):
                self.assertEqual(self.rpc("tools/list", headers={**HEADERS, **extra}).status_code, 421 if "Host" in extra else 403)

    def test_initialize_and_read_only_tools(self):
        r = self.rpc("initialize", {"protocolVersion": "2025-11-25",
                     "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["result"]["serverInfo"]["name"], "Avito AI Manager PRO")
        tools = self.rpc("tools/list").json()["result"]["tools"]
        self.assertEqual({t["name"] for t in tools},
                         {"connection_status", "active_listings", "listing_statistics"})
        for tool in tools:
            self.assertTrue(tool["annotations"]["readOnlyHint"])
            self.assertFalse(tool["annotations"]["destructiveHint"])

    def test_private_fields_not_returned(self):
        result = self.tool("active_listings")
        self.assertFalse(result.get("isError", False))
        self.assertEqual(result["structuredContent"]["listings"], [{"id": 7, "title": "Synthetic"}])
        self.assertNotIn("private-", str(result))

    def test_stats_partial_not_zero(self):
        result = self.tool("listing_statistics", {"days": 7})["structuredContent"]
        self.assertIsNone(result["totals"]["views"])
        self.assertEqual(result["observed_window"]["views"], 12)
        self.assertEqual(result["listings"][0]["covered_days"]["views"], 1)
        self.assertEqual(result["scope"], "single_page_currently_active_listings")

    def test_no_write_tool_and_bad_parameters(self):
        for name, args in [("delete_listing", {}), ("active_listings", {"page": 0}),
                           ("listing_statistics", {"days": 31}), ("active_listings", {"page": True})]:
            with self.subTest(name=name, args=args):
                r = self.tool(name, args)
                self.assertTrue(r["isError"])
        self.assertEqual(self.avito.calls, [])

    def test_api_error_sanitized(self):
        with patch.object(self.avito, "listings", side_effect=RuntimeError("SECRET VALUE")):
            result = self.tool("active_listings")
        self.assertEqual(result["structuredContent"], {"error": "avito_unavailable_or_invalid_response"})
        self.assertNotIn("SECRET VALUE", str(result))

    def test_connection_status_only(self):
        result = self.tool("connection_status")["structuredContent"]
        self.assertEqual(set(result.values()), {"available"})
        self.assertNotIn("private-", str(result))

    def test_config_fails_closed(self):
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(KeyError):
            app_from_env()

if __name__ == "__main__":
    unittest.main()
