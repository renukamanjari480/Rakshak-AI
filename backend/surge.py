"""Sudden crowd surge detection using rolling baseline speed and persistence filtering."""

from __future__ import annotations

from collections import deque
from typing import Any, Deque, Dict, List

import numpy as np


class SurgeDetector:
    """Detects sudden increases in collective movement speed relative to a rolling baseline."""

    def __init__(self, baseline_window: int = 60) -> None:
        self.baseline_speeds: Deque[float] = deque(maxlen=baseline_window)
        self._ema_speed: float = 0.0
        self._surge_since: float | None = None

    def reset(self) -> None:
        self.baseline_speeds.clear()
        self._ema_speed = 0.0
        self._surge_since = None

    def update(
        self,
        vectors: List[Dict[str, Any]],
        ts_epoch: float,
        thresholds: Dict[str, Any],
        region_name: str = "Monitored Zone",
    ) -> Dict[str, Any]:
        min_people = int(thresholds.get("surge_min_people", 4))
        min_speed = float(thresholds.get("surge_min_speed_px_sec", 55.0))
        warn_mult = float(thresholds.get("surge_speed_multiplier_warning", 1.65))
        crit_mult = float(thresholds.get("surge_speed_multiplier_critical", 2.25))
        persist_sec = float(thresholds.get("surge_persistence_sec", 1.5))

        speeds = [float(v["speed"]) for v in vectors]
        people_involved = len(speeds)
        inst_avg = float(np.mean(speeds)) if speeds else 0.0

        self._ema_speed = inst_avg if self._ema_speed == 0.0 else (0.4 * inst_avg + 0.6 * self._ema_speed)

        # Compute baseline before possibly adding current sample
        if len(self.baseline_speeds) >= 8:
            baseline = float(np.median(self.baseline_speeds))
        elif len(self.baseline_speeds) > 0:
            baseline = float(np.mean(self.baseline_speeds))
        else:
            baseline = max(self._ema_speed, 18.0)

        effective_base = max(baseline, 18.0)
        ratio = self._ema_speed / effective_base
        pct_change = ((self._ema_speed - effective_base) / effective_base) * 100.0

        is_elevated = (
            people_involved >= min_people
            and self._ema_speed >= min_speed
            and ratio >= warn_mult
            and len(self.baseline_speeds) >= 8
        )

        # Only feed normal/non-surge frames into baseline so a surge doesn't erase itself
        if not is_elevated and people_involved >= 2:
            self.baseline_speeds.append(self._ema_speed)

        if is_elevated:
            if self._surge_since is None:
                self._surge_since = ts_epoch
            duration = ts_epoch - self._surge_since
        else:
            self._surge_since = None
            duration = 0.0

        status = "NORMAL"
        if duration >= persist_sec:
            if ratio >= crit_mult or (self._ema_speed >= min_speed * 1.6 and ratio >= warn_mult):
                status = "CRITICAL"
            else:
                status = "WARNING"

        return {
            "current_speed_px_sec": round(self._ema_speed, 1),
            "baseline_speed_px_sec": round(effective_base, 1),
            "pct_change": round(pct_change, 1),
            "speed_ratio": round(ratio, 2),
            "people_involved": people_involved,
            "affected_region": region_name,
            "duration_sec": round(duration, 1),
            "status": status,
        }
