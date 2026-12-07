"""Injectable time. Wall time and monotonic time have separate meanings (spec section 4)."""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone


class Clock:
    def utc(self) -> datetime:
        return datetime.now(timezone.utc)

    def monotonic(self) -> float:
        # CLOCK_MONOTONIC excludes suspend on Linux, so suspended time is never simulated.
        return time.monotonic()

    def iso(self) -> str:
        return iso(self.utc())


class FakeClock(Clock):
    def __init__(self, start: str = "2026-12-07T09:00:00+00:00") -> None:
        self._utc = datetime.fromisoformat(start)
        self._mono = 1000.0

    def utc(self) -> datetime:
        return self._utc

    def monotonic(self) -> float:
        return self._mono

    def advance(self, seconds: float) -> None:
        self._utc += timedelta(seconds=seconds)
        self._mono += seconds

    def suspend(self, seconds: float) -> None:
        """Wall time passes while the monotonic clock does not."""
        self._utc += timedelta(seconds=seconds)


def iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def parse(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))
