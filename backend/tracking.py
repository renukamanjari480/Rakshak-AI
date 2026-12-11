"""Per-camera ByteTrack multi-object tracking for RAKSHAK AI."""

from __future__ import annotations

import inspect
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from backend.detection import Detection


def _iou(box_a: Tuple[float, float, float, float], box_b: Tuple[float, float, float, float]) -> float:
    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw = max(0.0, ix2 - ix1)
    ih = max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0.0:
        return 0.0
    area_a = max((ax2 - ax1) * (ay2 - ay1), 1e-6)
    area_b = max((bx2 - bx1) * (by2 - by1), 1e-6)
    return inter / (area_a + area_b - inter)


@dataclass
class _TrackState:
    track_id: int
    bbox: Tuple[float, float, float, float]
    vx: float = 0.0
    vy: float = 0.0
    score: float = 0.5
    lost_frames: int = 0
    hits: int = 1


class _FallbackByteTrack:
    """Two-stage high/low-confidence IoU+velocity ByteTrack implementation when Ultralytics tracker is unavailable."""

    def __init__(self, track_high_thresh: float = 0.45, track_low_thresh: float = 0.15, match_thresh: float = 0.25, max_lost: int = 25):
        self.track_high_thresh = track_high_thresh
        self.track_low_thresh = track_low_thresh
        self.match_thresh = match_thresh
        self.max_lost = max_lost
        self._next_id = 1
        self._tracks: Dict[int, _TrackState] = {}

    def update(self, detections: List[Detection]) -> List[Dict[str, Any]]:
        # Predict next bbox by constant velocity
        predicted: Dict[int, Tuple[float, float, float, float]] = {}
        for tid, st in self._tracks.items():
            x1, y1, x2, y2 = st.bbox
            predicted[tid] = (x1 + st.vx, y1 + st.vy, x2 + st.vx, y2 + st.vy)

        high_dets = [d for d in detections if d.confidence >= self.track_high_thresh]
        low_dets = [d for d in detections if self.track_low_thresh <= d.confidence < self.track_high_thresh]

        unmatched_tracks = set(self._tracks.keys())
        matched: List[Tuple[int, Detection]] = []

        def _match_stage(det_list: List[Detection], min_iou: float) -> List[Detection]:
            rem_dets = list(det_list)
            pairs: List[Tuple[float, int, int]] = []
            for di, det in enumerate(rem_dets):
                for tid in unmatched_tracks:
                    score = _iou(predicted[tid], det.bbox)
                    if score >= min_iou:
                        pairs.append((score, tid, di))
            pairs.sort(reverse=True, key=lambda x: x[0])
            used_dets = set()
            for _, tid, di in pairs:
                if tid in unmatched_tracks and di not in used_dets:
                    unmatched_tracks.remove(tid)
                    used_dets.add(di)
                    matched.append((tid, rem_dets[di]))
            return [d for i, d in enumerate(rem_dets) if i not in used_dets]

        unmatched_high = _match_stage(high_dets, self.match_thresh)
        _match_stage(low_dets, max(self.match_thresh, 0.30))

        # Update matched
        out: List[Dict[str, Any]] = []
        for tid, det in matched:
            st = self._tracks[tid]
            ox1, oy1, ox2, oy2 = st.bbox
            nx1, ny1, nx2, ny2 = det.bbox
            ocx, ocy = 0.5 * (ox1 + ox2), 0.5 * (oy1 + oy2)
            ncx, ncy = 0.5 * (nx1 + nx2), 0.5 * (ny1 + ny2)
            st.vx = 0.6 * (ncx - ocx) + 0.4 * st.vx
            st.vy = 0.6 * (ncy - ocy) + 0.4 * st.vy
            st.bbox = det.bbox
            st.score = det.confidence
            st.lost_frames = 0
            st.hits += 1
            out.append({"track_id": tid, "bbox": det.bbox, "confidence": round(det.confidence, 3)})

        # Age unmatched tracks
        to_del = []
        for tid in unmatched_tracks:
            st = self._tracks[tid]
            st.lost_frames += 1
            st.bbox = predicted[tid]
            st.vx *= 0.8
            st.vy *= 0.8
            if st.lost_frames > self.max_lost:
                to_del.append(tid)
        for tid in to_del:
            del self._tracks[tid]

        # Spawn new tracks from high-conf detections
        for det in unmatched_high:
            tid = self._next_id
            self._next_id += 1
            self._tracks[tid] = _TrackState(track_id=tid, bbox=det.bbox, score=det.confidence)
            out.append({"track_id": tid, "bbox": det.bbox, "confidence": round(det.confidence, 3)})

        return out


class _DetBoxesAdapter:
    """Adapter matching Ultralytics Results.boxes interface expected by BYTETracker.update."""

    def __init__(self, xywh: np.ndarray, conf: np.ndarray, cls: np.ndarray):
        self.xywh = np.atleast_2d(xywh).astype(np.float32) if np.size(xywh) else np.zeros((0, 4), dtype=np.float32)
        self.conf = np.atleast_1d(conf).astype(np.float32) if np.size(conf) else np.zeros((0,), dtype=np.float32)
        self.cls = np.atleast_1d(cls).astype(np.float32) if np.size(cls) else np.zeros((0,), dtype=np.float32)

    @property
    def xyxy(self) -> np.ndarray:
        if len(self.xywh) == 0:
            return np.zeros((0, 4), dtype=np.float32)
        cx, cy, w, h = self.xywh[:, 0], self.xywh[:, 1], self.xywh[:, 2], self.xywh[:, 3]
        return np.stack([cx - 0.5 * w, cy - 0.5 * h, cx + 0.5 * w, cy + 0.5 * h], axis=1)

    def __len__(self) -> int:
        return len(self.conf)

    def __getitem__(self, idx: Any) -> "_DetBoxesAdapter":
        return _DetBoxesAdapter(self.xywh[idx], self.conf[idx], self.cls[idx])


class PersonTracker:
    """Isolated per-camera ByteTrack tracker using Ultralytics BYTETracker with safe fallback."""

    def __init__(self, frame_rate: int = 15) -> None:
        self.frame_rate = max(int(frame_rate), 5)
        self._bt: Any = None
        self._fallback = _FallbackByteTrack()
        self._use_ultralytics = False
        self._init_ultralytics_tracker()

    def _init_ultralytics_tracker(self) -> None:
        try:
            from ultralytics.trackers.byte_tracker import BYTETracker

            args = SimpleNamespace(
                tracker_type="bytetrack",
                track_high_thresh=0.25,
                track_low_thresh=0.10,
                new_track_thresh=0.28,
                track_buffer=30,
                match_thresh=0.80,
                fuse_score=True,
            )
            params = inspect.signature(BYTETracker.__init__).parameters
            if "frame_rate" in params:
                self._bt = BYTETracker(args, frame_rate=self.frame_rate)
            else:
                self._bt = BYTETracker(args)
            self._use_ultralytics = True
        except Exception:
            self._bt = None
            self._use_ultralytics = False

    def reset(self) -> None:
        self._fallback = _FallbackByteTrack()
        bt = self._bt
        if bt is not None and hasattr(bt, "reset"):
            bt.reset()
        else:
            self._init_ultralytics_tracker()

    def update(self, detections: List[Detection], frame: Optional[np.ndarray] = None) -> List[Dict[str, Any]]:
        bt = self._bt
        if self._use_ultralytics and bt is not None:
            try:
                if detections:
                    xywh = []
                    confs = []
                    clss = []
                    for d in detections:
                        x1, y1, x2, y2 = d.bbox
                        xywh.append([0.5 * (x1 + x2), 0.5 * (y1 + y2), max(x2 - x1, 1.0), max(y2 - y1, 1.0)])
                        confs.append(d.confidence)
                        clss.append(float(d.class_id))
                    adapter = _DetBoxesAdapter(
                        np.asarray(xywh, dtype=np.float32),
                        np.asarray(confs, dtype=np.float32),
                        np.asarray(clss, dtype=np.float32),
                    )
                else:
                    adapter = _DetBoxesAdapter(
                        np.zeros((0, 4), dtype=np.float32),
                        np.zeros((0,), dtype=np.float32),
                        np.zeros((0,), dtype=np.float32),
                    )
                tracks = bt.update(adapter, img=frame)
                out: List[Dict[str, Any]] = []
                if tracks is not None and len(tracks) > 0:
                    for tr in np.atleast_2d(tracks):
                        # Ultralytics BYTETracker returns [x1, y1, x2, y2, track_id, score, cls, idx]
                        x1, y1, x2, y2, tid, score = float(tr[0]), float(tr[1]), float(tr[2]), float(tr[3]), int(tr[4]), float(tr[5])
                        out.append({"track_id": tid, "bbox": (x1, y1, x2, y2), "confidence": round(score, 3)})
                return out
            except Exception:
                self._use_ultralytics = False

        return self._fallback.update(detections)
