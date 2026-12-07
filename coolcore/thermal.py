"""Sustained-temperature detection with hysteresis.

Brief spikes (opening an app, a browser tab loading) must not trigger mode
changes. A state change needs the temperature to stay above (or below) the
threshold for a sustained period, and auto-actions have a minimum dwell time.
"""
from __future__ import annotations

from collections import deque

NORMAL, WARNING, CRITICAL, UNKNOWN = "normal", "warning", "critical", "unknown"


class ThermalGuard:
    def __init__(self, warning=85.0, critical=95.0, sustain_s=30.0, recover_s=60.0,
                 hysteresis=8.0):
        self.configure(warning, critical, sustain_s, recover_s, hysteresis)
        self.samples: deque[tuple[float, float]] = deque()
        self.state = UNKNOWN
        self.since = 0.0

    def configure(self, warning, critical, sustain_s, recover_s, hysteresis):
        self.warning = float(warning)
        self.critical = max(float(critical), self.warning + 1)
        self.sustain_s = max(5.0, float(sustain_s))
        self.recover_s = max(10.0, float(recover_s))
        self.hysteresis = max(1.0, float(hysteresis))

    def _window(self, now: float, seconds: float) -> list[float]:
        return [t for ts, t in self.samples if ts >= now - seconds]

    def _covers(self, now: float, seconds: float) -> bool:
        return bool(self.samples) and self.samples[0][0] <= now - seconds * 0.9

    def update(self, now: float, temp: float | None) -> tuple[str, str] | None:
        """Feed a reading. Returns (old_state, new_state) when the state changes."""
        if temp is None:
            if self.state != UNKNOWN:
                old, self.state, self.since = self.state, UNKNOWN, now
                self.samples.clear()
                return old, UNKNOWN
            return None
        self.samples.append((now, float(temp)))
        horizon = max(self.sustain_s, self.recover_s) * 1.5
        while self.samples and self.samples[0][0] < now - horizon:
            self.samples.popleft()

        new = self.state
        if self.state == UNKNOWN:
            new = NORMAL
        sustain = self._window(now, self.sustain_s)
        covered = self._covers(now, self.sustain_s)
        hot_fraction = (sum(1 for t in sustain if t >= self.warning) / len(sustain)) if sustain else 0
        crit_fraction = (sum(1 for t in sustain if t >= self.critical) / len(sustain)) if sustain else 0

        if covered and crit_fraction >= 0.8:
            new = CRITICAL
        elif covered and hot_fraction >= 0.8 and self.state in (NORMAL, UNKNOWN):
            new = WARNING
        elif self.state in (WARNING, CRITICAL):
            recover = self._window(now, self.recover_s)
            if self.state == CRITICAL and covered and crit_fraction < 0.2 and hot_fraction >= 0.5:
                new = WARNING
            if self._covers(now, self.recover_s) and recover and \
                    max(recover) < self.warning - self.hysteresis / 2 and \
                    sum(recover) / len(recover) < self.warning - self.hysteresis:
                new = NORMAL
        if new != self.state:
            old, self.state, self.since = self.state, new, now
            return old, new
        return None

    def average(self, now: float, seconds: float = 30.0) -> float | None:
        w = self._window(now, seconds)
        return sum(w) / len(w) if w else None
