"""Per-person movement vectors, speed estimation, dwell time, and optical flow analysis."""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Deque, Dict, List, Optional, Tuple

import cv2
import numpy as np


@dataclass
class TrackMotionState:
    track_id: int
    history: Deque[Tuple[float, float, float, float, float]] = field(
        default_factory=lambda: deque(maxlen=30)
    )  # (ts, cx, cy, fx, fy)
    vx: float = 0.0
    vy: float = 0.0
    speed_px_sec: float = 0.0
    angle_deg: Optional[float] = None
    first_seen_ts: float = 0.0
    last_seen_ts: float = 0.0
    roi_enter_ts: Optional[float] = None
    dwell_sec: float = 0.0
    in_roi: bool = False


def point_in_polygon(pt: Tuple[float, float], polygon_norm: List[List[float]], width: int, height: int) -> bool:
    if not polygon_norm or len(polygon_norm) < 3:
        return True
    poly = np.array([[p[0] * width, p[1] * height] for p in polygon_norm], dtype=np.float32)
    return cv2.pointPolygonTest(poly, (float(pt[0]), float(pt[1])), False) >= 0


class MovementAnalyzer:
    """Computes per-track motion vectors, speeds, dwell times, and frame optical flow."""

    def __init__(self, max_jump_px: float = 160.0):
        self.tracks: Dict[int, TrackMotionState] = {}
        self.max_jump_px = max_jump_px
        self._prev_flow_gray: Optional[np.ndarray] = None

    def reset(self) -> None:
        self.tracks.clear()
        self._prev_flow_gray = None

    def update(
        self,
        tracked_objects: List[Dict[str, Any]],
        ts_epoch: float,
        frame_shape: Tuple[int, int, int],
        roi_polygon: Optional[List[List[float]]] = None,
        frame_bgr: Optional[np.ndarray] = None,
    ) -> Dict[str, Any]:
        """Update motion state for all active tracks and compute aggregate movement analytics."""
        h, w = frame_shape[:2]
        active_ids = set()
        speeds: List[float] = []
        angles: List[float] = []
        vectors: List[Dict[str, Any]] = []
        roi_dwells: List[float] = []

        for obj in tracked_objects:
            tid = int(obj["track_id"])
            x1, y1, x2, y2 = obj["bbox"]
            cx = 0.5 * (x1 + x2)
            cy = 0.5 * (y1 + y2)
            fx = cx
            fy = float(y2)
            active_ids.add(tid)

            state = self.tracks.get(tid)
            if state is None:
                state = TrackMotionState(track_id=tid, first_seen_ts=ts_epoch, last_seen_ts=ts_epoch)
                self.tracks[tid] = state

            if state.history:
                t_prev, prev_cx, prev_cy, _, _ = state.history[-1]
                # Use a slightly wider baseline window (up to 5 frames back) when available for stability
                if len(state.history) >= 4:
                    t_base, base_cx, base_cy, _, _ = state.history[-4]
                else:
                    t_base, base_cx, base_cy = t_prev, prev_cx, prev_cy

                dt_step = max(ts_epoch - t_prev, 1e-3)
                step_dist = math.hypot(cx - prev_cx, cy - prev_cy)
                dt_base = max(ts_epoch - t_base, 1e-3)
                base_dx = cx - base_cx
                base_dy = cy - base_cy
                base_dist = math.hypot(base_dx, base_dy)

                if step_dist <= self.max_jump_px:
                    inst_vx = base_dx / dt_base
                    inst_vy = base_dy / dt_base
                    inst_speed = base_dist / dt_base
                    # Smooth velocity with EMA
                    alpha = 0.45
                    state.vx = alpha * inst_vx + (1 - alpha) * state.vx
                    state.vy = alpha * inst_vy + (1 - alpha) * state.vy
                    state.speed_px_sec = alpha * inst_speed + (1 - alpha) * state.speed_px_sec
                    if state.speed_px_sec >= 5.0:
                        state.angle_deg = math.degrees(math.atan2(state.vy, state.vx)) % 360.0
                else:
                    # Suppress ID-switch teleport spike
                    state.speed_px_sec *= 0.5

            state.history.append((ts_epoch, cx, cy, fx, fy))
            state.last_seen_ts = ts_epoch

            in_roi = point_in_polygon((fx, fy), roi_polygon or [], w, h)
            state.in_roi = in_roi
            if in_roi:
                if state.roi_enter_ts is None:
                    state.roi_enter_ts = ts_epoch
                state.dwell_sec = ts_epoch - state.roi_enter_ts
                roi_dwells.append(state.dwell_sec)
            else:
                state.roi_enter_ts = None
                state.dwell_sec = 0.0

            obj["center"] = (cx, cy)
            obj["footpoint"] = (fx, fy)
            obj["vx"] = state.vx
            obj["vy"] = state.vy
            obj["speed_px_sec"] = round(state.speed_px_sec, 1)
            obj["has_velocity"] = len(state.history) >= 2
            obj["angle_deg"] = round(state.angle_deg, 1) if state.angle_deg is not None else None
            obj["dwell_sec"] = round(state.dwell_sec, 1)
            obj["in_roi"] = in_roi

            if len(state.history) >= 2:
                speeds.append(state.speed_px_sec)
            if state.angle_deg is not None and state.speed_px_sec >= 6.0:
                angles.append(state.angle_deg)
                vectors.append(
                    {
                        "track_id": tid,
                        "cx": cx,
                        "cy": cy,
                        "fx": fx,
                        "fy": fy,
                        "vx": state.vx,
                        "vy": state.vy,
                        "speed": state.speed_px_sec,
                        "angle": state.angle_deg,
                        "in_roi": in_roi,
                    }
                )

        # Prune stale track states (> 15s unseen)
        stale_ids = [tid for tid, st in self.tracks.items() if tid not in active_ids and (ts_epoch - st.last_seen_ts) > 15.0]
        for tid in stale_ids:
            del self.tracks[tid]

        # Dominant movement angle via vector sum
        dominant_angle = 0.0
        if vectors:
            sum_vx = sum(v["vx"] for v in vectors)
            sum_vy = sum(v["vy"] for v in vectors)
            if math.hypot(sum_vx, sum_vy) > 1e-3:
                dominant_angle = math.degrees(math.atan2(sum_vy, sum_vx)) % 360.0

        # Optical flow magnitude map for flow heatmaps (downscaled 160x90 for laptop speed)
        flow_mag = None
        flow_vec = None
        if frame_bgr is not None:
            small_gray = cv2.cvtColor(cv2.resize(frame_bgr, (160, 90)), cv2.COLOR_BGR2GRAY)
            if self._prev_flow_gray is not None:
                flow = cv2.calcOpticalFlowFarneback(
                    self._prev_flow_gray, small_gray, None, 0.5, 2, 11, 2, 5, 1.1, 0
                )
                mag, _ = cv2.cartToPolar(flow[..., 0], flow[..., 1])
                flow_mag = mag
                flow_vec = flow
            self._prev_flow_gray = small_gray

        return {
            "avg_speed_px_sec": round(float(np.mean(speeds)), 1) if speeds else 0.0,
            "max_speed_px_sec": round(float(np.max(speeds)), 1) if speeds else 0.0,
            "dominant_angle_deg": round(dominant_angle, 1),
            "moving_count": len(vectors),
            "avg_dwell_sec": round(float(np.mean(roi_dwells)), 1) if roi_dwells else 0.0,
            "vectors": vectors,
            "flow_mag": flow_mag,
            "flow_vec": flow_vec,
        }
