import unittest
from unittest.mock import patch, MagicMock
from avito_manager.transport import HttpsTransport, HttpResponse, TransportError, MAX_RESPONSE

class HttpsTests(unittest.TestCase):
    @patch("avito_manager.transport.http.client.HTTPSConnection")
    def test_fixed_host_tls_timeout_and_close(self, factory):
        conn = factory.return_value
        res = conn.getresponse.return_value.__enter__.return_value
        res.status, res.read.return_value = 200, b'{}'
        result = HttpsTransport(9).request("GET", "/core/v1/accounts/self", {"Authorization":"Bearer fake"}, None)
        self.assertEqual(result.body, b'{}')
        self.assertEqual(factory.call_args.args[0], "api.avito.ru")
        self.assertEqual(factory.call_args.kwargs["timeout"], 9)
        self.assertTrue(factory.call_args.kwargs["context"].check_hostname)
        conn.close.assert_called_once()
    @patch("avito_manager.transport.http.client.HTTPSConnection")
    def test_redirect_body_discarded(self, factory):
        conn = factory.return_value
        res = conn.getresponse.return_value.__enter__.return_value
        res.status, res.getheader.return_value = 302, None
        result = HttpsTransport().request("POST", "/token", {}, b"fake")
        self.assertEqual(result.status, 302)
        self.assertEqual(result.body, b"")
        conn.request.assert_called_once()
        res.read.assert_not_called()
        conn.close.assert_called_once()
    @patch("avito_manager.transport.http.client.HTTPSConnection")
    def test_oversize_response_rejected(self, factory):
        conn = factory.return_value
        res = conn.getresponse.return_value.__enter__.return_value
        res.status, res.read.return_value = 200, b"x" * (MAX_RESPONSE + 1)
        with self.assertRaises(TransportError):
            HttpsTransport().request("GET", "/core/v1/accounts/self", {}, None)
        conn.close.assert_called_once()
    @patch("avito_manager.transport.http.client.HTTPSConnection")
    def test_timeout_error_sanitized(self, factory):
        conn = factory.return_value
        conn.request.side_effect = TimeoutError("private secret")
        with self.assertRaises(TransportError) as err:
            HttpsTransport().request("POST", "/token", {}, b"fake")
        self.assertNotIn("private", str(err.exception))
        conn.close.assert_called_once()
