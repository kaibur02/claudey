"""Viewer leases. One per browser tab; arrival and departure are debounced transitions."""
from __future__ import annotations

from .clock import Clock

LEASE_SEC = 15.0
LEAVE_DEBOUNCE_SEC = 4.0


class Presence:
    def __init__(self, clock: Clock) -> None:
        self.clock = clock
        self.leases: dict[str, tuple[float, float]] = {}
        self.observed = False
        self._empty_since: float | None = None

    def heartbeat(self, tab: str, visible: bool) -> None:
        if visible:
            self.leases[tab] = (self.clock.monotonic() + LEASE_SEC, self.clock.utc().timestamp() + LEASE_SEC)
        else:
            self.leases.pop(tab, None)

    def release(self, tab: str) -> None:
        self.leases.pop(tab, None)

    def poll(self) -> str | None:
        """Return 'arrived' or 'left' when the observed state changes."""
        mono, wall = self.clock.monotonic(), self.clock.utc().timestamp()
        # Both clocks: the monotonic one does not advance across suspend.
        self.leases = {t: v for t, v in self.leases.items() if v[0] > mono and v[1] > wall}
        if self.leases:
            self._empty_since = None
            if not self.observed:
                self.observed = True
                return "arrived"
        elif self.observed:
            if self._empty_since is None:
                self._empty_since = mono
            elif mono - self._empty_since >= LEAVE_DEBOUNCE_SEC:
                self.observed = False
                self._empty_since = None
                return "left"
        return None
