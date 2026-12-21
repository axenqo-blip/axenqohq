"""Shared helpers: API errors, input validation and a small in-memory rate limiter."""
import re
import threading
import time
from collections import defaultdict, deque


class ApiError(Exception):
    def __init__(self, status, message, code="", field=""):
        super().__init__(message)
        self.status, self.message, self.code, self.field = status, message, code, field


def bad(message, field=""):
    return ApiError(400, message, "invalid", field)


LABELS = {"example_output": "example result", "example_input": "example brief", "tagline": "one-line summary", "terms": "revision policy"}


def text(payload, key, limit, required=True, minimum=1):
    name = LABELS.get(key, key.replace("_", " "))
    value = payload.get(key, "")
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise bad(f"Check the {name} field.", key)
    value = value.replace("\x00", "").strip()
    if required and len(value) < minimum:
        raise bad(f"Enter {name}." if minimum <= 1 else f"{name.capitalize()} needs at least {minimum} characters.", key)
    if len(value) > limit:
        raise bad(f"{name.capitalize()} must be {limit} characters or fewer.", key)
    return value


def clean_model_text(value, limit=20000):
    """Model output is stored and displayed as inert text. Strip control characters and cap the size."""
    value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", value or "")
    return value[:limit].strip()


class RateLimiter:
    def __init__(self):
        self.hits = defaultdict(deque)
        self.lock = threading.Lock()

    def allow(self, key, limit, window):
        now = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] > window:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            if len(self.hits) > 20000:
                for k in [k for k, v in self.hits.items() if not v][:5000]:
                    self.hits.pop(k, None)
            return True


LIMITER = RateLimiter()
