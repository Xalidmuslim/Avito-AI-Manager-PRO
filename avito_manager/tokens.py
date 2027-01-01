import math
import time
from threading import Lock

class TokenCache:
    def __init__(self, fetch, clock=time.monotonic):
        self._fetch = fetch
        self._clock = clock
        self._lock = Lock()
        self._token = None
        self._expires = 0

    def get(self):
        with self._lock:
            now = self._clock()
            if self._token is not None and now < self._expires:
                return self._token
            token, ttl = self._fetch()
            if not isinstance(token, str) or not token.strip():
                raise ValueError("Invalid token")
            if isinstance(ttl, bool) or not isinstance(ttl, (int, float)) or not math.isfinite(ttl) or ttl <= 0:
                raise ValueError("Invalid token lifetime")
            self._token = token
            self._expires = now + ttl - min(30, ttl * 0.1)
            return token

    def invalidate(self):
        with self._lock:
            self._token = None
            self._expires = 0
