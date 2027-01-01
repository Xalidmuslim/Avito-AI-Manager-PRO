"""Account-scoped, read-only Avito client (v0.1 candidate)."""
import json
import re
import time
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode

from .tokens import TokenCache
from .transport import ApiError, HttpsTransport, TransportError, allowed

STATUSES = ("active", "removed", "old", "blocked", "rejected")

def positive_int(value):
    return type(value) is int and value > 0

def decode(response):
    if not 200 <= response.status < 300:
        raise ApiError(response.status)
    try:
        value = json.loads(response.body)
    except (ValueError, UnicodeError, RecursionError):
        raise TransportError("Invalid API response") from None
    if not isinstance(value, dict):
        raise TransportError("Unexpected API response shape")
    return value

def retry_delay(response, attempt):
    value = response.headers.get("retry-after")
    if value is None:
        return 2 ** attempt
    try:
        if str(value).strip().isdigit():
            delay = int(value)
        else:
            delay = max(0, (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds())
    except (TypeError, ValueError, OverflowError):
        return None
    return delay if 0 <= delay <= 30 else None

class AvitoClient:
    def __init__(self, credentials, *, transport=None, sleep=time.sleep):
        self._credentials = credentials
        self._transport = transport if transport is not None else HttpsTransport()
        self._sleep = sleep
        self._tokens = TokenCache(self._fetch_token)

    def _fetch_token(self):
        body = urlencode({
            "grant_type": "client_credentials",
            "client_id": self._credentials.client_id,
            "client_secret": self._credentials.client_secret,
        }).encode("ascii")
        response = self._transport.request("POST", "/token", {
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        }, body)
        result = decode(response)
        value, ttl = result.get("access_token"), result.get("expires_in")
        # Bearer token syntax per RFC 6750; prevents header injection.
        if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", value):
            raise TransportError("Invalid authorization response")
        if type(ttl) is not int or ttl <= 0 or ttl > 31_536_000:
            raise TransportError("Invalid token lifetime")
        if str(result.get("token_type", "Bearer")).lower() != "bearer":
            raise TransportError("Unsupported token type")
        return value, ttl

    def authenticate(self):
        """Check authentication without returning the token."""
        self._tokens.get()

    def _read(self, method, path, payload=None):
        if not allowed(method, path) or path == "/token":
            raise ValueError("Endpoint not permitted")
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        refreshed = False
        for attempt in range(3):
            token = self._tokens.get()
            headers = {"Accept":"application/json","Authorization":f"Bearer {token}"}
            if body is not None:
                headers["Content-Type"] = "application/json"
            try:
                response = self._transport.request(method, path, headers, body)
            except TransportError:
                if attempt == 2:
                    raise
                self._sleep(2 ** attempt)
                continue
            if response.status == 401 and not refreshed and attempt < 2:
                self._tokens.invalidate()
                refreshed = True
                continue
            if response.status in (429, 500, 502, 503, 504) and attempt < 2:
                delay = retry_delay(response, attempt)
                if delay is not None:
                    self._sleep(delay)
                    continue
            return decode(response)
        raise TransportError("Retry limit reached")

    def profile(self):
        result = self._read("GET", "/core/v1/accounts/self")
        if not positive_int(result.get("id")):
            raise TransportError("Profile identifier missing or invalid")
        return result

    def listings(self, *, page=1, per_page=25, statuses=("active",)):
        if not positive_int(page) or not positive_int(per_page) or per_page >= 100:
            raise ValueError("Invalid page parameters")
        if not isinstance(statuses, (list, tuple)) or not statuses or any(s not in STATUSES for s in statuses):
            raise ValueError("Invalid listing status")
        path = "/core/v1/items?" + urlencode({"per_page":per_page,"page":page,"status":",".join(statuses)})
        result = self._read("GET", path)
        if not isinstance(result.get("resources"), list):
            raise TransportError("Listing collection missing")
        return result

    def statistics(self, item_ids, date_from, date_to):
        if not isinstance(item_ids, (list, tuple)) or not 1 <= len(item_ids) <= 200 or not all(positive_int(i) for i in item_ids):
            raise ValueError("Expected 1–200 positive item identifiers")
        if type(date_from) is not date or type(date_to) is not date or not 0 <= (date_to-date_from).days < 270:
            raise ValueError("Invalid statistics date range")
        user_id = self.profile()["id"]
        result = self._read("POST", f"/stats/v1/accounts/{user_id}/items", {
            "itemIds": list(dict.fromkeys(item_ids)),
            "dateFrom": date_from.isoformat(), "dateTo": date_to.isoformat(),
            "fields": ["uniqViews", "uniqContacts", "uniqFavorites"], "periodGrouping":"day",
        })
        if not isinstance(result.get("result"), dict) or not isinstance(result["result"].get("items"), list):
            raise TransportError("Statistics collection missing")
        return result
