"""Incident pre/post video clip capture, evidence packaging, and retention management."""

from __future__ import annotations

import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional, Tuple

import cv2
import numpy as np

from backend.storage import StorageManager


BASE_DIR = Path(__file__).resolve().parent.parent
INCIDENTS_DIR = BASE_DIR / "outputs" / "incidents"
INCIDENTS_DIR.mkdir(parents=True, exist_ok=True)


class CameraClipBuffer:
    """Thread-safe circular buffer of recent annotated frames for pre/post incident clip export."""

    def __init__(self, max_seconds: float = 12.0) -> None:
        self.max_seconds = max_seconds
        self._frames: Deque[Tuple[float, np.ndarray]] = deque()
        self._lock = threading.Lock()

    def push(self, ts_epoch: float, frame: np.ndarray) -> None:
        with self._lock:
            small = cv2.resize(frame, (640, 360))
            self._frames.append((ts_epoch, small))
            cutoff = ts_epoch - self.max_seconds
            while self._frames and self._frames[0][0] < cutoff:
                self._frames.popleft()

    def snapshot_window(self, since_epoch: float, until_epoch: float) -> List[Tuple[float, np.ndarray]]:
        with self._lock:
            return [(ts, fr.copy()) for ts, fr in self._frames if since_epoch <= ts <= until_epoch]


class IncidentRecorder:
    """Saves pre-alert, post-alert, and combined replay clips with configurable retention."""

    def __init__(self, storage: StorageManager) -> None:
        self.storage = storage

    def _write_video(self, frames: List[Tuple[float, np.ndarray]], out_base: Path) -> str:
        if not frames:
            return ""
        h, w = frames[0][1].shape[:2]
        out_path = out_base.with_suffix(".mp4")
        writer = cv2.VideoWriter(str(out_path), cv2.VideoWriter_fourcc(*"mp4v"), 8.0, (w, h))
        if writer.isOpened():
            for _, fr in frames:
                writer.write(fr)
            writer.release()
            if out_path.exists() and out_path.stat().st_size > 200:
                return f"outputs/incidents/{out_path.name}"
        else:
            writer.release()
        return ""

    def record_incident(
        self,
        alert: Dict[str, Any],
        buffer: CameraClipBuffer,
        risk_assessment: Dict[str, Any],
        raw_snapshot: Optional[np.ndarray] = None,
    ) -> None:
        """Capture pre-alert frames immediately and schedule post-alert clip assembly in background."""
        sys_cfg = self.storage.get_setting("system")
        pre_sec = float(sys_cfg.get("incident_pre_seconds", 5))
        post_sec = float(sys_cfg.get("incident_post_seconds", 5))
        retention_days = int(sys_cfg.get("retention_days", 14))

        alert_ts = float(alert["ts_epoch"])
        incident_id = f"INC-{alert['alert_id'].replace('ALT-', '')}"
        camera_id = alert.get("camera_id") or "UNKNOWN"

        snapshot_rel = alert.get("snapshot_path", "")
        if not snapshot_rel and raw_snapshot is not None:
            snap_file = INCIDENTS_DIR / f"{incident_id}_snap.jpg"
            cv2.imwrite(str(snap_file), raw_snapshot, [cv2.IMWRITE_JPEG_QUALITY, 88])
            snapshot_rel = f"outputs/incidents/{snap_file.name}"

        pre_frames = buffer.snapshot_window(alert_ts - pre_sec, alert_ts)
        pre_rel = self._write_video(pre_frames, INCIDENTS_DIR / f"{incident_id}_pre")

        incident_rec = {
            "incident_id": incident_id,
            "alert_id": alert["alert_id"],
            "camera_id": camera_id,
            "ghat_id": alert["ghat_id"],
            "timestamp": alert["timestamp"],
            "pre_clip_path": pre_rel,
            "post_clip_path": "",
            "full_clip_path": pre_rel,
            "heatmap_path": alert.get("heatmap_path", ""),
            "snapshot_path": snapshot_rel,
            "evidence": alert.get("evidence", {}),
            "risk_assessment": risk_assessment,
            "retention_days": retention_days,
        }
        self.storage.insert_incident(incident_rec)

        # Spawn background post-event collector so video analysis never blocks
        def _finish_post():
            time.sleep(post_sec + 0.5)
            post_frames = buffer.snapshot_window(alert_ts, alert_ts + post_sec + 0.5)
            post_rel = self._write_video(post_frames, INCIDENTS_DIR / f"{incident_id}_post")
            full_frames = pre_frames + post_frames
            full_rel = self._write_video(full_frames, INCIDENTS_DIR / f"{incident_id}_full") or pre_rel
            incident_rec["post_clip_path"] = post_rel
            incident_rec["full_clip_path"] = full_rel
            self.storage.insert_incident(incident_rec)
            self.enforce_storage_limits()

        threading.Thread(target=_finish_post, daemon=True).start()

    def enforce_storage_limits(self) -> Dict[str, Any]:
        sys_cfg = self.storage.get_setting("system")
        max_mb = float(sys_cfg.get("max_storage_mb", 2048))
        retention_days = float(sys_cfg.get("retention_days", 14))
        now = time.time()
        removed = 0

        files = sorted(INCIDENTS_DIR.glob("*"), key=lambda p: p.stat().st_mtime)
        for p in list(files):
            age_days = (now - p.stat().st_mtime) / 86400.0
            if age_days > retention_days:
                p.unlink(missing_ok=True)
                removed += 1

        files = sorted(INCIDENTS_DIR.glob("*"), key=lambda p: p.stat().st_mtime)
        total_bytes = sum(p.stat().st_size for p in files if p.is_file())
        while total_bytes > max_mb * 1024 * 1024 and files:
            oldest = files.pop(0)
            total_bytes -= oldest.stat().st_size
            oldest.unlink(missing_ok=True)
            removed += 1

        return {"total_mb": round(total_bytes / (1024 * 1024), 2), "removed_files": removed}
