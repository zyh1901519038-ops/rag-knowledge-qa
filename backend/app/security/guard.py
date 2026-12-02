import ipaddress
from collections import OrderedDict, deque
from datetime import UTC, datetime
from math import ceil
from threading import Lock
from time import monotonic

from fastapi import Request

from app.config import Settings
from app.schemas import ErrorPayload


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, detail: dict | None = None):
        self.status = status
        self.payload = ErrorPayload(code=code, message=message, detail=detail)
        super().__init__(message)


class DemoGuard:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.rate_limits = {
            "chat": settings.chat_rate_limit,
            "upload": settings.upload_rate_limit,
            "eval": settings.eval_rate_limit,
        }
        self._windows: OrderedDict[tuple[str, str], deque[float]] = OrderedDict()
        self._lock = Lock()
        self.document_lock = Lock()
        self._day = self._today()
        self._used = 0
        self._reserved = 0

    @staticmethod
    def _today():
        return datetime.now(UTC).date()

    def _rollover(self):
        day = self._today()
        if day != self._day:
            self._day = day
            self._used = self._reserved = 0

    def check_rate(self, request: Request, action: str) -> None:
        if not self.settings.public_demo_mode:
            return
        ip = request.client.host if request.client else "unknown"
        if self.settings.trust_proxy_headers:
            forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
            if forwarded:
                try:
                    ip = str(ipaddress.ip_address(forwarded))
                except ValueError:
                    pass
        key = (ip, action)
        with self._lock:
            now = monotonic()
            while self._windows and next(iter(self._windows.values()))[-1] <= now - 3600:
                self._windows.popitem(last=False)
            window = self._windows.get(key, deque())
            while window and window[0] <= now - 3600:
                window.popleft()
            if len(window) >= self.rate_limits[action]:
                raise ApiError(
                    429,
                    "RATE_LIMITED",
                    f"Hourly {action} quota exceeded. Please retry later.",
                    {"retry_after_seconds": ceil(window[0] + 3600 - now)},
                )
            window.append(now)
            self._windows[key] = window
            self._windows.move_to_end(key)

    def budget_status(self) -> tuple[int, bool]:
        with self._lock:
            self._rollover()
            return self._used, (
                self.settings.public_demo_mode
                and self._used + self._reserved >= self.settings.daily_token_budget
            )

    def reserve(self, amount: int):
        with self._lock:
            self._rollover()
            if self._used + self._reserved + amount > self.settings.daily_token_budget:
                return None
            self._reserved += amount
            return self._day

    def settle(self, day, reserved: int, used: int) -> None:
        with self._lock:
            self._rollover()
            if self._day == day:
                self._reserved -= reserved
            self._used += used
