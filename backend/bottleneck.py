"""Bottleneck detection inside configurable ROI polygons."""

from __future__ import annotations

from typing import Any, Dict, List

import numpy as np


class BottleneckDetector:
    """Identifies sustained crowd accumulation paired with restricted movement inside an ROI."""

    def __init__(self) -> None:
        self._congested_since: float | None = None
        self._last_ts: float = 0.0

    def reset(self) -> None:
        self._congested_since = None
        self._last_ts = 0.0

    def update(
        self,
        tracked_objects: List[Dict[str, Any]],
        people_metrics: Dict[str, Any],
        ts_epoch: float,
        thresholds: Dict[str, Any],
        region_name: str = "Configured ROI",
    ) -> Dict[str, Any]:
        min_people = int(thresholds.get("bottleneck_min_people", 6))
        max_speed = float(thresholds.get("bottleneck_max_speed_px_sec", 18.0))
        persist_sec = float(thresholds.get("bottleneck_persistence_sec", 3.0))

        roi_objs = [o for o in tracked_objects if o.get("in_roi", True)]
        roi_count = len(roi_objs)
        roi_speeds = [float(o.get("speed_px_sec", 0.0)) for o in roi_objs if o.get("has_velocity", True)]
        avg_roi_speed = float(np.mean(roi_speeds)) if roi_speeds else 0.0

        inflow = int(people_metrics.get("inflow", 0))
        outflow = int(people_metrics.get("outflow", 0))
        accumulation = int(people_metrics.get("net_accumulation", 0))

        is_restricted = roi_count >= min_people and len(roi_speeds) >= max(min_people - 2, 3) and avg_roi_speed <= max_speed

        if is_restricted:
            if self._congested_since is None:
                self._congested_since = ts_epoch
            duration = ts_epoch - self._congested_since
        else:
            if self._congested_since is not None and (ts_epoch - self._last_ts) < 0.7:
                duration = ts_epoch - self._congested_since
            else:
                self._congested_since = None
                duration = 0.0

        self._last_ts = ts_epoch

        # Continuous bottleneck score 0..100
        density_factor = min(roi_count / max(min_people * 1.8, 1.0), 1.0)
        slow_factor = max(0.0, 1.0 - (avg_roi_speed / max(max_speed * 1.5, 1.0))) if roi_count >= 2 else 0.0
        dur_factor = min(duration / max(persist_sec * 2.0, 1.0), 1.0)
        bottleneck_score = round((0.40 * density_factor + 0.35 * slow_factor + 0.25 * dur_factor) * 100.0, 1)

        status = "NORMAL"
        if duration >= persist_sec:
            if roi_count >= int(min_people * 1.6) or duration >= persist_sec * 2.5:
                status = "CRITICAL"
            else:
                status = "WARNING"

        return {
            "roi_count": roi_count,
            "inflow": inflow,
            "outflow": outflow,
            "accumulation": accumulation,
            "avg_roi_speed_px_sec": round(avg_roi_speed, 1),
            "congestion_duration_sec": round(duration, 1),
            "bottleneck_score": bottleneck_score,
            "affected_region": region_name,
            "status": status,
        }
