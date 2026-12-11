"""Counter-flow detection module for identifying persistent opposing pedestrian flows."""

from __future__ import annotations

import math
from typing import Any, Dict, List


def _angle_diff_deg(a: float, b: float) -> float:
    d = abs(a - b) % 360.0
    return 360.0 - d if d > 180.0 else d


class CounterFlowDetector:
    """Detects opposing crowd movement vectors inside a configured ROI with persistence checks."""

    def __init__(self) -> None:
        self._active_since: float | None = None
        self._last_check_ts: float = 0.0

    def reset(self) -> None:
        self._active_since = None
        self._last_check_ts = 0.0

    def update(
        self,
        vectors: List[Dict[str, Any]],
        dominant_angle_deg: float,
        ts_epoch: float,
        thresholds: Dict[str, Any],
        region_name: str = "Configured ROI",
    ) -> Dict[str, Any]:
        roi_vectors = [v for v in vectors if v.get("in_roi", True) and v.get("speed", 0.0) >= 8.0]
        min_people = int(thresholds.get("counterflow_min_people", 4))
        angle_thresh = float(thresholds.get("counterflow_angle_deg", 125.0))
        warn_pct = float(thresholds.get("counterflow_pct_warning", 22.0))
        crit_pct = float(thresholds.get("counterflow_pct_critical", 38.0))
        persist_sec = float(thresholds.get("counterflow_persistence_sec", 2.0))

        total_moving = len(roi_vectors)
        opposing_ids: List[int] = []
        opposing_pct = 0.0

        if total_moving >= min_people:
            for v in roi_vectors:
                if _angle_diff_deg(float(v["angle"]), dominant_angle_deg) >= angle_thresh:
                    opposing_ids.append(int(v["track_id"]))
            # Guard against 1-person jitter: require at least 2 opposing people
            if len(opposing_ids) >= 2:
                opposing_pct = (len(opposing_ids) / total_moving) * 100.0
            else:
                opposing_ids = []

        if opposing_pct >= warn_pct:
            if self._active_since is None:
                self._active_since = ts_epoch
            duration = ts_epoch - self._active_since
        else:
            # Decay slowly on brief frame drop
            if self._active_since is not None and (ts_epoch - self._last_check_ts) < 0.8:
                duration = ts_epoch - self._active_since
            else:
                self._active_since = None
                duration = 0.0

        self._last_check_ts = ts_epoch

        status = "NORMAL"
        if duration >= persist_sec:
            if opposing_pct >= crit_pct and len(opposing_ids) >= 3:
                status = "CRITICAL"
            elif opposing_pct >= warn_pct:
                status = "WARNING"

        return {
            "opposing_pct": round(opposing_pct, 1),
            "tracked_moving": total_moving,
            "opposing_count": len(opposing_ids),
            "opposing_ids": opposing_ids,
            "dominant_angle_deg": round(dominant_angle_deg, 1),
            "affected_region": region_name,
            "duration_sec": round(duration, 1),
            "status": status,
        }
