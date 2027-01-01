"""Small HTTPS transport with an explicit read-only endpoint allowlist."""
import http.client
import re
import ssl
from dataclasses import dataclass, field

HOST = "api.avito.ru"
MAX_RESPONSE = 4 * 1024 * 1024

class TransportError(RuntimeError):
    """Sanitized network or response error."""

class ApiError(RuntimeError):
    def __init__(self, status):
        self.status = status
        super().__init__(f"Avito API HTTP {status}")

@dataclass(frozen=True)
class HttpResponse:
    status: int
    headers: dict = field(repr=False)
    body: bytes = field(repr=False)

def allowed(method, path):
    return (
        (method, path) in {("POST", "/token"), ("GET", "/core/v1/accounts/self")}
        or (method == "GET" and re.fullmatch(
            r"/core/v1/items\?per_page=[0-9]+&page=[0-9]+&status=(?:active|removed|old|blocked|rejected)(?:%2C(?:active|removed|old|blocked|rejected))*", path) is not None)
        or (method == "POST" and re.fullmatch(r"/stats/v1/accounts/[1-9][0-9]*/items", path) is not None)
    )

class HttpsTransport:
    def __init__(self, timeout=15):
        if not isinstance(timeout, (int, float)) or not 1 <= timeout <= 60:
            raise ValueError("Invalid timeout")
        self.timeout = timeout

    def request(self, method, path, headers, body):
        if not allowed(method, path):
            raise ValueError("Endpoint not permitted")
        # No proxy, redirects, or user-supplied host. Standard TLS verification.
        conn = http.client.HTTPSConnection(HOST, timeout=self.timeout, context=ssl.create_default_context())
        try:
            conn.request(method, path, body=body, headers=headers)
            with conn.getresponse() as res:
                # Error bodies may contain credentials or personal data; discard.
                if not 200 <= res.status < 300:
                    return HttpResponse(res.status, {"retry-after": res.getheader("Retry-After")}, b"")
                data = res.read(MAX_RESPONSE + 1)
                if len(data) > MAX_RESPONSE:
                    raise TransportError("Response exceeds size limit")
                return HttpResponse(res.status, {}, data)
        except (OSError, http.client.HTTPException, UnicodeError, ValueError):
            raise TransportError("HTTPS request failed") from None
        finally:
            conn.close()
