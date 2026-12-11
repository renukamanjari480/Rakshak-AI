"""OpenCV crowd density, movement flow, and risk zone heatmap generator with sliding time windows."""

from __future__ import annotations

import time
from collections import deque
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional, Tuple

import cv2
import numpy as np


BASE_DIR = Path(__file__).resolve().parent.parent
HEATMAP_OUT_DIR = BASE_DIR / "outputs" / "heatmaps"
HEATMAP_OUT_DIR.mkdir(parents=True, exist_ok=True)


class HeatmapGenerator:
    """Maintains timestamped spatial accumulators and renders 3 heatmap modes via OpenCV."""

    GRID_W = 160
    GRID_H = 90

    def __init__(self, max_history_sec: float = 960.0) -> None:
        self.max_history_sec = max_history_sec
        # Each sample: (ts_epoch, density_grid, flow_grid, risk_grid)
        self.samples: Deque[Tuple[float, np.ndarray, np.ndarray, np.ndarray]] = deque()
        self.last_frame: Optional[np.ndarray] = None
        self.last_vectors: List[Dict[str, Any]] = []

    def reset(self) -> None:
        self.samples.clear()
        self.last_frame = None
        self.last_vectors = []

    def update(
        self,
        frame: np.ndarray,
        tracked_objects: List[Dict[str, Any]],
        vectors: List[Dict[str, Any]],
        flow_mag: Optional[np.ndarray],
        counterflow_ids: List[int],
        bottleneck_status: str,
        surge_status: str,
        ts_epoch: float,
    ) -> None:
        h, w = frame.shape[:2]
        self.last_frame = frame.copy()
        self.last_vectors = list(vectors)

        density_grid = np.zeros((self.GRID_H, self.GRID_W), dtype=np.float32)
        risk_grid = np.zeros((self.GRID_H, self.GRID_W), dtype=np.float32)

        cf_set = set(counterflow_ids)
        for obj in tracked_objects:
            fx, fy = obj.get("footpoint", obj.get("center", (0.0, 0.0)))
            gx = int(np.clip((fx / max(w, 1)) * (self.GRID_W - 1), 0, self.GRID_W - 1))
            gy = int(np.clip((fy / max(h, 1)) * (self.GRID_H - 1), 0, self.GRID_H - 1))
            density_grid[gy, gx] += 1.0

            risk_weight = 0.0
            tid = int(obj["track_id"])
            if tid in cf_set:
                risk_weight += 1.8
            if surge_status in ("WARNING", "CRITICAL") and float(obj.get("speed_px_sec", 0.0)) > 55.0:
                risk_weight += 1.4
            if bottleneck_status in ("WARNING", "CRITICAL") and obj.get("in_roi", False):
                risk_weight += 1.2
            if risk_weight > 0.0:
                risk_grid[gy, gx] += risk_weight

        if flow_mag is not None and flow_mag.shape == (self.GRID_H, self.GRID_W):
            flow_grid = np.clip(flow_mag.astype(np.float32), 0.0, 12.0)
        else:
            flow_grid = np.zeros((self.GRID_H, self.GRID_W), dtype=np.float32)
            for v in vectors:
                gx = int(np.clip((v["fx"] / max(w, 1)) * (self.GRID_W - 1), 0, self.GRID_W - 1))
                gy = int(np.clip((v["fy"] / max(h, 1)) * (self.GRID_H - 1), 0, self.GRID_H - 1))
                flow_grid[gy, gx] += min(float(v["speed"]) / 40.0, 4.0)

        self.samples.append((ts_epoch, density_grid, flow_grid, risk_grid))
        cutoff = ts_epoch - self.max_history_sec
        while self.samples and self.samples[0][0] < cutoff:
            self.samples.popleft()

    def _aggregate_grid(self, mode: str, window_sec: float, ref_ts: Optional[float] = None) -> np.ndarray:
        if not self.samples:
            return np.zeros((self.GRID_H, self.GRID_W), dtype=np.float32)
        now_ts = ref_ts if ref_ts is not None else self.samples[-1][0]
        since = now_ts - window_sec
        idx = 1 if mode == "density" else (2 if mode == "flow" else 3)
        acc = np.zeros((self.GRID_H, self.GRID_W), dtype=np.float32)
        count = 0
        for ts, d, fl, r in self.samples:
            if ts >= since:
                acc += (d if idx == 1 else (fl if idx == 2 else r))
                count += 1
        if count > 0 and mode == "flow":
            acc = acc / max(count * 0.4, 1.0)
        return acc

    def render(
        self,
        mode: str = "density",
        window_sec: float = 60.0,
        view_mode: str = "overlay",
        base_frame: Optional[np.ndarray] = None,
        roi_polygon: Optional[List[List[float]]] = None,
        counting_line: Optional[Dict[str, Any]] = None,
        camera_id: str = "",
    ) -> Optional[np.ndarray]:
        """Render heatmap image ('density' | 'flow' | 'risk') in 'overlay', 'pure', 'spatial_map', or 'side_by_side' view."""
        frame = base_frame if base_frame is not None else self.last_frame
        if frame is None:
            if view_mode != "spatial_map":
                return None
            h, w = 480, 854
            frame = np.full((h, w, 3), (24, 14, 8), dtype=np.uint8)
        else:
            h, w = frame.shape[:2]

        grid = self._aggregate_grid(mode, window_sec)
        blurred = cv2.GaussianBlur(grid, (19, 19), 0)
        max_val = float(np.max(blurred))
        if max_val > 1e-6:
            norm = np.clip((blurred / max_val) * 255.0, 0, 255).astype(np.uint8)
        else:
            norm = np.zeros_like(blurred, dtype=np.uint8)

        resized_norm = cv2.resize(norm, (w, h), interpolation=cv2.INTER_CUBIC)
        cmap = cv2.COLORMAP_JET if mode != "flow" else cv2.COLORMAP_TURBO
        colored = cv2.applyColorMap(resized_norm, cmap)

        # Build an actual spatial map canvas (no raw CCTV video underneath)
        if view_mode == "spatial_map":
            map_canvas = np.full((h, w, 3), (36, 20, 10), dtype=np.uint8)  # Deep navy BGR
            # Blend colored heatmap smoothly onto dark spatial map base
            heat_alpha = np.clip((resized_norm.astype(np.float32) / 255.0) * 0.92, 0.0, 0.92)
            heat_a3 = np.repeat(heat_alpha[:, :, None], 3, axis=2)
            map_canvas = (map_canvas.astype(np.float32) * (1.0 - heat_a3) + colored.astype(np.float32) * heat_a3).astype(np.uint8)

            # Coordinate sector grid lines
            cols, rows = 8, 5
            for c_i in range(1, cols):
                x = int(c_i * w / cols)
                cv2.line(map_canvas, (x, 38), (x, h - 24), (80, 52, 32), 1)
            for r_i in range(1, rows):
                y = int(38 + r_i * (h - 62) / rows)
                cv2.line(map_canvas, (0, y), (w, y), (80, 52, 32), 1)

            # ROI polygon & counting line on map
            if roi_polygon and len(roi_polygon) >= 3:
                pts = np.array([[int(p[0] * w), int(p[1] * h)] for p in roi_polygon], dtype=np.int32)
                cv2.polylines(map_canvas, [pts], True, (238, 211, 34), 2)
                cv2.putText(map_canvas, "MONITORED ZONE (ROI)", (pts[0][0] + 6, max(pts[0][1] - 6, 54)), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (238, 211, 34), 1, cv2.LINE_AA)
            if counting_line and "p1" in counting_line and "p2" in counting_line:
                p1 = (int(counting_line["p1"][0] * w), int(counting_line["p1"][1] * h))
                p2 = (int(counting_line["p2"][0] * w), int(counting_line["p2"][1] * h))
                cv2.line(map_canvas, p1, p2, (110, 225, 255), 2)

            # Plot tracked points & directional flow arrows on spatial map
            for v in self.last_vectors[:70]:
                fx, fy = int(v["fx"]), int(v["fy"])
                cv2.circle(map_canvas, (fx, fy), 4, (255, 255, 255), -1)
                mag = max(float(v["speed"]), 1.0)
                scale = min(max(mag / 3.5, 14.0), 40.0)
                nx = v["vx"] / max(np.hypot(v["vx"], v["vy"]), 1e-3)
                ny = v["vy"] / max(np.hypot(v["vx"], v["vy"]), 1e-3)
                cv2.arrowedLine(map_canvas, (fx, fy), (int(fx + nx * scale), int(fy + ny * scale)), (0, 255, 220), 2, tipLength=0.35)

            # Top header & intensity scale bar
            cv2.rectangle(map_canvas, (0, 0), (w, 36), (24, 14, 6), -1)
            cv2.putText(map_canvas, f"SPATIAL CROWD MAP | {camera_id or 'CAMERA'} | MODE: {mode.upper()} ({int(window_sec)}s)", (12, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.54, (240, 248, 255), 2, cv2.LINE_AA)
            cv2.rectangle(map_canvas, (0, h - 24), (w, h), (24, 14, 6), -1)
            cv2.putText(map_canvas, "INTENSITY: LOW (BLUE)  ->  MODERATE (GREEN/YELLOW)  ->  HIGH CONGESTION (RED)", (12, h - 7), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (200, 220, 240), 1, cv2.LINE_AA)
            return map_canvas

        # Mask out very cold background so original frame stays crisp
        alpha_mask = (resized_norm.astype(np.float32) / 255.0) * 0.62
        alpha_3 = np.repeat(alpha_mask[:, :, None], 3, axis=2)

        overlay = (frame.astype(np.float32) * (1.0 - alpha_3) + colored.astype(np.float32) * alpha_3).astype(np.uint8)

        # For movement flow heatmap, draw directional vector arrows
        if mode == "flow" and self.last_vectors:
            for v in self.last_vectors[:60]:
                cx, cy = int(v["cx"]), int(v["cy"])
                mag = max(float(v["speed"]), 1.0)
                scale = min(max(mag / 3.5, 14.0), 42.0)
                nx = v["vx"] / max(np.hypot(v["vx"], v["vy"]), 1e-3)
                ny = v["vy"] / max(np.hypot(v["vx"], v["vy"]), 1e-3)
                ex = int(cx + nx * scale)
                ey = int(cy + ny * scale)
                cv2.arrowedLine(overlay, (cx, cy), (ex, ey), (0, 255, 220), 2, tipLength=0.35)
                cv2.arrowedLine(colored, (cx, cy), (ex, ey), (255, 255, 255), 2, tipLength=0.35)

        if view_mode == "pure":
            return colored
        if view_mode == "side_by_side":
            left = cv2.resize(frame, (w // 2, h // 2))
            right = cv2.resize(overlay, (w // 2, h // 2))
            cv2.putText(left, "ORIGINAL", (14, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (230, 240, 255), 2)
            cv2.putText(right, f"HEATMAP ({mode.upper()})", (14, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 230, 210), 2)
            return np.hstack([left, right])
        return overlay

    def save_snapshot(
        self,
        camera_id: str,
        mode: str = "risk",
        window_sec: float = 60.0,
        view_mode: str = "overlay",
        roi_polygon: Optional[List[List[float]]] = None,
        counting_line: Optional[Dict[str, Any]] = None,
    ) -> str:
        img = self.render(
            mode=mode,
            window_sec=window_sec,
            view_mode=view_mode,
            roi_polygon=roi_polygon,
            counting_line=counting_line,
            camera_id=camera_id,
        )
        if img is None:
            return ""
        fname = f"{camera_id}_{mode}_{view_mode}_{int(time.time() * 1000)}.jpg"
        out_path = HEATMAP_OUT_DIR / fname
        cv2.imwrite(str(out_path), img, [cv2.IMWRITE_JPEG_QUALITY, 88])
        return f"outputs/heatmaps/{fname}"
