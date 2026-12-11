"""Optional crowd-level abnormal behaviour indicator module (NO facial or personal identity recognition)."""

from __future__ import annotations

import math
from collections import deque
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional, Tuple

import numpy as np


BASE_DIR = Path(__file__).resolve().parent.parent


def _angle_diff(a: float, b: float) -> float:
    d = abs(a - b) % 360.0
    return 360.0 - d if d > 180.0 else d


class BehaviourAnalyzer:
    """Detects crowd-level visible indicators: running, rapid direction shifts, possible falling, dispersal.

    Note: Never performs facial recognition or claims psychological panic diagnosis.
    All indicators require human operator verification.
    """

    def __init__(self, pose_model_path: Optional[Path] = None) -> None:
        self.pose_model_path = pose_model_path or (BASE_DIR / "models" / "yolo11n-pose.pt")
        self._pose_model = None
        self._angle_hist: Dict[int, Deque[Tuple[float, float]]] = {}
        self._prev_centroid_dist: Optional[float] = None

    def reset(self) -> None:
        self._angle_hist.clear()
        self._prev_centroid_dist = None

    def update(
        self,
        tracked_objects: List[Dict[str, Any]],
        vectors: List[Dict[str, Any]],
        ts_epoch: float,
        thresholds: Dict[str, Any],
    ) -> Dict[str, Any]:
        run_speed = float(thresholds.get("running_speed_px_sec", 135.0))
        running_ids: List[int] = []
        rapid_turn_ids: List[int] = []
        fall_candidate_ids: List[int] = []

        for obj in tracked_objects:
            tid = int(obj["track_id"])
            speed = float(obj.get("speed_px_sec", 0.0))
            angle = obj.get("angle_deg")
            x1, y1, x2, y2 = obj["bbox"]
            bw = max(x2 - x1, 1.0)
            bh = max(y2 - y1, 1.0)
            aspect = bh / bw

            if speed >= run_speed:
                running_ids.append(tid)

            # Horizontal posture / low-speed wide box indicator (possible person on ground)
            if aspect < 0.72 and speed < 18.0 and bw > 28.0:
                fall_candidate_ids.append(tid)

            if angle is not None and speed >= 20.0:
                hist = self._angle_hist.setdefault(tid, deque(maxlen=10))
                hist.append((ts_epoch, float(angle)))
                for old_ts, old_ang in hist:
                    if 0.2 <= (ts_epoch - old_ts) <= 1.2 and _angle_diff(float(angle), old_ang) >= 105.0:
                        rapid_turn_ids.append(tid)
                        break

        # Sudden dispersal check: expanding radial spread from group centroid
        dispersal = False
        if len(vectors) >= 5:
            pts = np.array([[v["cx"], v["cy"]] for v in vectors], dtype=np.float32)
            centroid = np.mean(pts, axis=0)
            mean_dist = float(np.mean(np.linalg.norm(pts - centroid, axis=1)))
            if self._prev_centroid_dist is not None and (mean_dist - self._prev_centroid_dist) > 12.0:
                avg_spd = float(np.mean([v["speed"] for v in vectors]))
                if avg_spd > run_speed * 0.65:
                    dispersal = True
            self._prev_centroid_dist = mean_dist
        else:
            self._prev_centroid_dist = None

        indicators: List[Dict[str, Any]] = []
        if len(running_ids) >= 2:
            indicators.append(
                {
                    "type": "SUDDEN_RUNNING",
                    "count": len(running_ids),
                    "confidence": round(min(0.55 + 0.08 * len(running_ids), 0.92), 2),
                    "detail": f"{len(running_ids)} tracked individuals moving above {run_speed:.0f} px/s.",
                }
            )
        if len(rapid_turn_ids) >= 3:
            indicators.append(
                {
                    "type": "RAPID_DIRECTION_CHANGE",
                    "count": len(rapid_turn_ids),
                    "confidence": round(min(0.50 + 0.07 * len(rapid_turn_ids), 0.88), 2),
                    "detail": f"{len(rapid_turn_ids)} individuals exhibited >105° directional reversals within 1.2s.",
                }
            )
        if fall_candidate_ids:
            indicators.append(
                {
                    "type": "PERSON_ON_GROUND_CANDIDATE",
                    "count": len(fall_candidate_ids),
                    "confidence": 0.62,
                    "detail": f"{len(fall_candidate_ids)} horizontal posture bounding box(es) observed; verify visually.",
                }
            )
        if dispersal:
            indicators.append(
                {
                    "type": "SUDDEN_DISPERSAL",
                    "count": len(vectors),
                    "confidence": 0.68,
                    "detail": "Outward radial crowd expansion at elevated movement speed.",
                }
            )

        score = min(
            len(running_ids) * 14.0 + len(rapid_turn_ids) * 10.0 + len(fall_candidate_ids) * 22.0 + (28.0 if dispersal else 0.0),
            100.0,
        )

        return {
            "indicators": indicators,
            "running_count": len(running_ids),
            "rapid_turn_count": len(rapid_turn_ids),
            "fall_candidate_count": len(fall_candidate_ids),
            "dispersal_detected": dispersal,
            "behaviour_score": round(score, 1),
            "requires_operator_verification": len(indicators) > 0,
            "privacy_note": "Crowd-level kinematics only; no facial recognition or identity tracking.",
        }
