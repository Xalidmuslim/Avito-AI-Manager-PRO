import json
import unittest
from datetime import date
from avito_manager.diagnostics import diagnose
from avito_manager.transport import ApiError, TransportError

class Stub:
    def authenticate(self): pass
    def profile(self): return {"id": 123456, "email": "private@example.org"}
    def listings(self): return {"resources": [{"id": 987654, "title": "private listing"}]}
    def statistics(self, ids, start, end):
        assert ids == [987654]
        return {"result":{"items":[{"itemId":987654}]}}

class DiagnosticsTests(unittest.TestCase):
    def test_only_capability_status_and_no_account_data(self):
        report = diagnose(Stub(), today=date(2027,1,1))
        self.assertEqual(report, {"authentication":"available","profile":"available","listings":"available","statistics":"available"})
        self.assertNotIn("private", json.dumps(report))
        self.assertNotIn("987654", json.dumps(report))
    def test_denied_statistics_is_not_fake_zero(self):
        class Denied(Stub):
            def statistics(self,*args): raise ApiError(403)
        self.assertEqual(diagnose(Denied())["statistics"], "denied_http_403")
    def test_no_listings_means_statistics_not_tested(self):
        class Empty(Stub):
            def listings(self): return {"resources":[]}
        self.assertEqual(diagnose(Empty())["statistics"], "not_tested_no_items")
    def test_bad_credentials_abort_probes(self):
        class Denied(Stub):
            def authenticate(self): raise ApiError(401)
            def profile(self): raise AssertionError("must not proceed")
        report = diagnose(Denied())
        self.assertEqual(report["authentication"], "denied_http_401")
        self.assertEqual(report["profile"], "not_tested")
    def test_network_failure_does_not_expose_exception(self):
        class Broken(Stub):
            def profile(self): raise TransportError("private secret")
        report = diagnose(Broken())
        self.assertEqual(report["profile"], "transport_or_schema_error")
        self.assertEqual(report["statistics"], "not_tested")
        self.assertNotIn("private", json.dumps(report))
