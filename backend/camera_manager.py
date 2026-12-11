"""Multi-camera background video processing, AI pipeline orchestration, and live JPEG streams."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import cv2
import numpy as np

from backend.alert_manager import AlertManager
from backend.behaviour_analysis import BehaviourAnalyzer
from backend.bottleneck import BottleneckDetector
from backend.counterflow import CounterFlowDetector
from backend.detection import PersonDetector, assess_frame_quality
from backend.heatmap import HeatmapGenerator
from backend.incident_replay import CameraClipBuffer, IncidentRecorder
from backend.movement import MovementAnalyzer
from backend.people_count import PeopleCounter
from backend.risk_engine import RiskEngine
from backend.storage import StorageManager, utc_now_iso
from backend.surge import SurgeDetector


BASE_DIR = Path(__file__).resolve().parent.parent
SNAPSHOTS_DIR = BASE_DIR / "outputs" / "snapshots"
SNAPSHOTS_DIR.mkdir(parents=True, exist_ok=True)


def _encode_jpeg(frame: np.ndarray, quality: int = 80) -> bytes:
    ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, quality])
    return buf.tobytes() if ok else b""


class CameraWorker:
    """Isolated background worker executing the complete AI safety pipeline for one camera."""

    def __init__(
        self,
        camera_id: str,
        detector: PersonDetector,
        storage: StorageManager,
        alert_manager: AlertManager,
        incident_recorder: IncidentRecorder,
    ) -> None:
        self.camera_id = camera_id
        self.detector = detector
        self.storage = storage
        self.alert_manager = alert_manager
        self.incident_recorder = incident_recorder

        self.tracker = None
        self.movement = MovementAnalyzer()
        self.counter = PeopleCounter()
        self.counterflow = CounterFlowDetector()
        self.surge = SurgeDetector()
        self.bottleneck = BottleneckDetector()
        self.heatmap = HeatmapGenerator()
        self.behaviour = BehaviourAnalyzer()
        self.risk_engine = RiskEngine()
        self.clip_buffer = CameraClipBuffer(max_seconds=14.0)

        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._pause_event = threading.Event()
        self._lock = threading.Lock()

        self.loop_video = True
        self.risk_window_sec = 60.0
        self.heatmap_mode = "density"
        self.heatmap_window_sec = 60.0

        self.latest_raw_jpg: bytes = b""
        self.latest_annotated_jpg: bytes = b""
        self.latest_frame_bgr: Optional[np.ndarray] = None
        self.latest_annotated_bgr: Optional[np.ndarray] = None
        self.latest_snapshot_path: str = ""

        self.state: Dict[str, Any] = {
            "camera_id": camera_id,
            "processing_status": "IDLE",
            "fps": 0.0,
            "frame_index": 0,
            "people": {"current_count": 0, "roi_count": 0, "inflow": 0, "outflow": 0, "net_accumulation": 0, "queue_length": 0, "occupancy_threshold_pct": 0.0, "occupancy_capacity_pct": 0.0},
            "movement": {"avg_speed_px_sec": 0.0, "max_speed_px_sec": 0.0, "dominant_angle_deg": 0.0, "moving_count": 0, "avg_dwell_sec": 0.0},
            "counterflow": {"opposing_pct": 0.0, "tracked_moving": 0, "opposing_count": 0, "duration_sec": 0.0, "status": "NORMAL"},
            "surge": {"current_speed_px_sec": 0.0, "baseline_speed_px_sec": 0.0, "pct_change": 0.0, "people_involved": 0, "duration_sec": 0.0, "status": "NORMAL"},
            "bottleneck": {"roi_count": 0, "inflow": 0, "outflow": 0, "accumulation": 0, "avg_roi_speed_px_sec": 0.0, "congestion_duration_sec": 0.0, "bottleneck_score": 0.0, "status": "NORMAL"},
            "behaviour": {"indicators": [], "behaviour_score": 0.0, "requires_operator_verification": False},
            "risk": {"risk_score": 0.0, "risk_level": "NORMAL", "trend": "STABLE", "contributing_indicators": [], "explanation": "Awaiting video stream.", "data_quality": "GOOD", "confidence": 0.0, "suggested_action": "Start camera processing."},
            "quality": {"frozen": False, "blocked": False, "blurred": False, "low_light": False, "issues": [], "quality_label": "GOOD"},
            "tracks": [],
            "error": "",
        }

    def start(self, source_type: str, source_uri: str, loop_video: bool = True) -> None:
        self.stop()
        self._stop_event.clear()
        self._pause_event.clear()
        self.loop_video = loop_video

        from backend.tracking import PersonTracker

        self.tracker = PersonTracker(frame_rate=15)
        self.movement.reset()
        self.counter.reset()
        self.counterflow.reset()
        self.surge.reset()
        self.bottleneck.reset()
        self.heatmap.reset()
        self.behaviour.reset()
        self.risk_engine.reset()

        self._thread = threading.Thread(
            target=self._run_loop, args=(source_type, source_uri), daemon=True
        )
        self._thread.start()

    def pause(self) -> None:
        self._pause_event.set()
        with self._lock:
            self.state["processing_status"] = "PAUSED"
        self.storage.update_camera_runtime(self.camera_id, "PAUSED")

    def resume(self) -> None:
        self._pause_event.clear()
        with self._lock:
            self.state["processing_status"] = "PROCESSING"
        self.storage.update_camera_runtime(self.camera_id, "PROCESSING")

    def stop(self) -> None:
        self._stop_event.set()
        self._pause_event.clear()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.5)
        self._thread = None
        with self._lock:
            self.state["processing_status"] = "IDLE"
        self.storage.update_camera_runtime(self.camera_id, "IDLE")

    def get_snapshot_state(self) -> Dict[str, Any]:
        with self._lock:
            return dict(self.state)

    def render_heatmap_jpeg(self, mode: str = "density", window_sec: float = 60.0, view_mode: str = "overlay") -> bytes:
        cam_cfg = self.storage.get_camera(self.camera_id) or {}
        img = self.heatmap.render(
            mode=mode,
            window_sec=window_sec,
            view_mode=view_mode,
            base_frame=self.latest_frame_bgr,
            roi_polygon=cam_cfg.get("roi_polygon"),
            counting_line=cam_cfg.get("counting_line"),
            camera_id=self.camera_id,
        )
        if img is None:
            return b""
        return _encode_jpeg(img, quality=84)

    def _open_capture(self, source_type: str, source_uri: str) -> Optional[cv2.VideoCapture]:
        if source_type == "webcam":
            idx = int(source_uri) if str(source_uri).isdigit() else 0
            cap = cv2.VideoCapture(idx)
        elif source_type == "video_file":
            p = Path(source_uri)
            if not p.is_absolute():
                p = BASE_DIR / source_uri
            cap = cv2.VideoCapture(str(p))
        elif source_type == "rtsp":
            cap = cv2.VideoCapture(source_uri)
        else:
            return None
        return cap if cap.isOpened() else None

    def _draw_overlay(
        self,
        frame: np.ndarray,
        cam_cfg: Dict[str, Any],
        tracked: List[Dict[str, Any]],
        people_m: Dict[str, Any],
        cf_m: Dict[str, Any],
        risk_m: Dict[str, Any],
        quality_m: Dict[str, Any],
    ) -> np.ndarray:
        vis = frame.copy()
        h, w = vis.shape[:2]

        # ROI polygon
        roi = cam_cfg.get("roi_polygon") or []
        if len(roi) >= 3:
            pts = np.array([[int(p[0] * w), int(p[1] * h)] for p in roi], dtype=np.int32)
            overlay = vis.copy()
            roi_color = (0, 65, 255) if risk_m["risk_level"] == "CRITICAL" else ((0, 170, 255) if risk_m["risk_level"] == "WARNING" else (210, 180, 30))
            cv2.fillPoly(overlay, [pts], roi_color)
            cv2.addWeighted(overlay, 0.12, vis, 0.88, 0, vis)
            cv2.polylines(vis, [pts], True, roi_color, 2)

        # Counting line
        cline = cam_cfg.get("counting_line") or {}
        if "p1" in cline and "p2" in cline:
            p1 = (int(cline["p1"][0] * w), int(cline["p1"][1] * h))
            p2 = (int(cline["p2"][0] * w), int(cline["p2"][1] * h))
            cv2.line(vis, p1, p2, (255, 210, 50), 2)
            mid = ((p1[0] + p2[0]) // 2, (p1[1] + p2[1]) // 2)
            ind = cline.get("in_direction", [0, 1])
            cv2.arrowedLine(vis, mid, (mid[0] + int(ind[0] * 26), mid[1] + int(ind[1] * 26)), (255, 210, 50), 2, tipLength=0.35)
            cv2.putText(vis, f"IN:{people_m['inflow']} OUT:{people_m['outflow']}", (p1[0], max(p1[1] - 8, 18)), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (255, 225, 110), 2)

        cf_ids = set(cf_m.get("opposing_ids", []))
        for obj in tracked:
            x1, y1, x2, y2 = [int(v) for v in obj["bbox"]]
            tid = int(obj["track_id"])
            spd = float(obj.get("speed_px_sec", 0.0))
            conf = float(obj.get("confidence", 0.0))

            if tid in cf_ids:
                box_col = (0, 145, 255)  # Amber/orange for counter-flow
            elif spd >= 135.0:
                box_col = (60, 60, 255)  # Red for sudden running
            else:
                box_col = (210, 220, 40)  # Crisp cyan-teal

            cv2.rectangle(vis, (x1, y1), (x2, y2), box_col, 2)
            label = f"ID:{tid} {spd:.0f}px/s ({conf:.2f})"
            cv2.putText(vis, label, (x1, max(y1 - 6, 14)), cv2.FONT_HERSHEY_SIMPLEX, 0.44, box_col, 1, cv2.LINE_AA)

            # Footpoint & movement vector arrow
            fx, fy = obj.get("footpoint", (0.5 * (x1 + x2), float(y2)))
            cv2.circle(vis, (int(fx), int(fy)), 3, (0, 255, 180), -1)
            vx, vy = float(obj.get("vx", 0.0)), float(obj.get("vy", 0.0))
            norm = np.hypot(vx, vy)
            if spd >= 8.0 and norm > 1e-3:
                cx, cy = int(0.5 * (x1 + x2)), int(0.5 * (y1 + y2))
                alen = min(max(spd * 0.25, 14.0), 38.0)
                ex, ey = int(cx + (vx / norm) * alen), int(cy + (vy / norm) * alen)
                cv2.arrowedLine(vis, (cx, cy), (ex, ey), (0, 255, 200), 2, tipLength=0.35)

        # Status HUD bar
        r_lvl = risk_m["risk_level"]
        hud_col = (40, 200, 90) if r_lvl == "NORMAL" else ((0, 165, 255) if r_lvl == "WARNING" else (60, 60, 245))
        cv2.rectangle(vis, (0, 0), (w, 34), (16, 28, 48), -1)
        hud_txt = (
            f"{self.camera_id} | PEOPLE: {people_m['current_count']} (ROI:{people_m['roi_count']}) | "
            f"RISK: {r_lvl} ({risk_m['risk_score']:.0f}) | QUALITY: {quality_m['quality_label']}"
        )
        cv2.putText(vis, hud_txt, (10, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.56, hud_col, 2, cv2.LINE_AA)
        return vis

    def _run_loop(self, source_type: str, source_uri: str) -> None:
        cap = self._open_capture(source_type, source_uri)
        ghats = {g["ghat_id"]: g for g in self.storage.list_ghats()}
        cam_cfg = self.storage.get_camera(self.camera_id) or {}
        ghat_cfg = ghats.get(cam_cfg.get("ghat_id", ""), {"name": cam_cfg.get("ghat_id", ""), "operational_threshold": 80, "estimated_capacity": 100})

        if cap is None:
            with self._lock:
                self.state["processing_status"] = "DISCONNECTED"
                self.state["error"] = f"Unable to open {source_type} source: {source_uri}"
            self.storage.update_camera_runtime(self.camera_id, "DISCONNECTED")
            self.alert_manager.create_alert(
                ghat_id=cam_cfg.get("ghat_id", "unknown"),
                ghat_name=ghat_cfg["name"],
                camera_id=self.camera_id,
                detection_type="CAMERA_FAILURE",
                risk_level="WARNING",
                affected_region=cam_cfg.get("zone_name", self.camera_id),
                snapshot_path=self.latest_snapshot_path,
                evidence={"reason": f"Failed to open source ({source_type}: {source_uri})"},
            )
            return

        src_fps = cap.get(cv2.CAP_PROP_FPS)
        if not src_fps or src_fps <= 1.0 or src_fps > 60.0:
            src_fps = 15.0
        target_dt = 1.0 / min(src_fps, 15.0)  # Process up to 15 FPS smoothly on laptop CPU

        with self._lock:
            self.state["processing_status"] = "PROCESSING"
            self.state["error"] = ""
        self.storage.update_camera_runtime(self.camera_id, "PROCESSING", last_frame_ts=utc_now_iso())

        prev_gray = None
        last_motion_ts = time.time()
        last_telemetry_ts = 0.0
        frame_idx = 0
        # Use video-time progression for video files so speed/persistence align with actual video FPS
        sim_epoch = time.time()
        video_step_sec = 1.0 / src_fps
        thresholds = self.storage.get_setting("thresholds")
        sys_cfg = self.storage.get_setting("system")
        all_sensors = self.storage.list_sensors()

        try:
            while not self._stop_event.is_set():
                if self._pause_event.is_set():
                    time.sleep(0.1)
                    continue

                t0 = time.time()
                ok, frame = cap.read()
                if not ok or frame is None:
                    if source_type == "video_file" and self.loop_video:
                        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        self.movement.tracks.clear()
                        self.counter.prev_side.clear()
                        continue
                    with self._lock:
                        self.state["processing_status"] = "DISCONNECTED"
                    self.storage.update_camera_runtime(self.camera_id, "DISCONNECTED")
                    self.alert_manager.create_alert(
                        ghat_id=cam_cfg.get("ghat_id", "unknown"),
                        ghat_name=ghat_cfg["name"],
                        camera_id=self.camera_id,
                        detection_type="CAMERA_FAILURE",
                        risk_level="WARNING",
                        affected_region=cam_cfg.get("zone_name", self.camera_id),
                        snapshot_path=self.latest_snapshot_path,
                        evidence={"reason": "Stream ended or lost frames."},
                    )
                    break

                frame_idx += 1
                # Resize large HD frames to 854x480 for responsive laptop CPU YOLO inference
                fh, fw = frame.shape[:2]
                if fw > 854:
                    scale = 854.0 / fw
                    frame = cv2.resize(frame, (854, int(fh * scale)))

                # Refresh dynamic settings from SQLite every ~15 frames
                if frame_idx % 15 == 1:
                    cam_cfg = self.storage.get_camera(self.camera_id) or cam_cfg
                    thresholds = self.storage.get_setting("thresholds")
                    sys_cfg = self.storage.get_setting("system")
                    ghats = {g["ghat_id"]: g for g in self.storage.list_ghats()}
                    ghat_cfg = ghats.get(cam_cfg.get("ghat_id", ""), ghat_cfg)
                    all_sensors = self.storage.list_sensors()

                is_offline = bool(sys_cfg.get("offline_mode", False))
                now_wall = time.time()
                ts_epoch = sim_epoch + (frame_idx * video_step_sec) if source_type == "video_file" else now_wall

                # 1. Frame quality assessment
                quality_m, prev_gray, last_motion_ts = assess_frame_quality(
                    frame, prev_gray, last_motion_ts, now_wall, thresholds
                )

                # Save latest valid raw snapshot periodically for camera failure evidence
                if frame_idx % 20 == 1 and not quality_m["blocked"]:
                    snap_file = SNAPSHOTS_DIR / f"{self.camera_id}_last.jpg"
                    cv2.imwrite(str(snap_file), frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
                    self.latest_snapshot_path = f"outputs/snapshots/{snap_file.name}"

                # 2. YOLO person detection + 3. ByteTrack tracking
                conf_t = float(cam_cfg.get("conf_threshold", thresholds.get("detection_confidence", 0.35)))
                iou_t = float(thresholds.get("iou_threshold", 0.45))

                if quality_m["blocked"] or quality_m["frozen"]:
                    detections = []
                else:
                    detections = self.detector.detect(
                        frame, conf_threshold=conf_t, iou_threshold=iou_t, imgsz=640, offline_mode=is_offline
                    )

                tracked = self.tracker.update(detections, frame=frame)

                # 4. Movement analysis
                roi_poly = cam_cfg.get("roi_polygon") or []
                mov_m = self.movement.update(tracked, ts_epoch, frame.shape, roi_polygon=roi_poly, frame_bgr=frame)

                # 5. People counting
                people_m = self.counter.update(
                    tracked,
                    frame.shape,
                    cam_cfg.get("counting_line") or {},
                    operational_threshold=int(ghat_cfg.get("operational_threshold", 80)),
                    estimated_capacity=int(ghat_cfg.get("estimated_capacity", 100)),
                )

                # 6. Counter-flow, Surge, Bottleneck
                zone_name = cam_cfg.get("zone_name") or cam_cfg.get("name") or self.camera_id
                cf_m = self.counterflow.update(mov_m["vectors"], mov_m["dominant_angle_deg"], ts_epoch, thresholds, region_name=zone_name)
                surge_m = self.surge.update(mov_m["vectors"], ts_epoch, thresholds, region_name=zone_name)
                bn_m = self.bottleneck.update(tracked, people_m, ts_epoch, thresholds, region_name=zone_name)

                # 7. Behaviour analysis (crowd-level only)
                beh_m = self.behaviour.update(tracked, mov_m["vectors"], ts_epoch, thresholds)

                # 8. Heatmap update
                self.heatmap.update(
                    frame,
                    tracked,
                    mov_m["vectors"],
                    mov_m["flow_mag"],
                    cf_m["opposing_ids"],
                    bn_m["status"],
                    surge_m["status"],
                    ts_epoch,
                )

                # 9. Risk Engine
                ghat_sensors = [
                    {"sensor_id": s["sensor_id"], "value": s["last_reading"], "unit": s["unit"], "expected_max": s["expected_max"], "health": s["health"]}
                    for s in all_sensors
                    if s["ghat_id"] == cam_cfg.get("ghat_id")
                ]
                risk_m = self.risk_engine.evaluate(
                    ts_epoch,
                    people_m,
                    mov_m,
                    cf_m,
                    surge_m,
                    bn_m,
                    beh_m,
                    quality_m,
                    ghat_sensors,
                    thresholds,
                    window_sec=self.risk_window_sec,
                )

                # 10. Render overlays & buffer incident clips
                annotated = self._draw_overlay(frame, cam_cfg, tracked, people_m, cf_m, risk_m, quality_m)
                self.latest_frame_bgr = frame
                self.latest_annotated_bgr = annotated
                self.latest_raw_jpg = _encode_jpeg(frame, quality=76)
                self.latest_annotated_jpg = _encode_jpeg(annotated, quality=80)
                self.clip_buffer.push(now_wall, annotated)

                # 11. Alert generation (never turn poor visibility into crowd emergency!)
                self._evaluate_alerts(cam_cfg, ghat_cfg, people_m, cf_m, surge_m, bn_m, beh_m, quality_m, risk_m, frame)

                # 12. Persist telemetry snapshot every ~1.5s
                if now_wall - last_telemetry_ts >= 1.5:
                    last_telemetry_ts = now_wall
                    self.storage.insert_telemetry(
                        {
                            "ts": utc_now_iso(),
                            "ts_epoch": now_wall,
                            "camera_id": self.camera_id,
                            "ghat_id": cam_cfg.get("ghat_id", ""),
                            "people_count": people_m["current_count"],
                            "inflow": people_m["inflow"],
                            "outflow": people_m["outflow"],
                            "net_accumulation": people_m["net_accumulation"],
                            "avg_speed": mov_m["avg_speed_px_sec"],
                            "dominant_angle": mov_m["dominant_angle_deg"],
                            "counterflow_pct": cf_m["opposing_pct"],
                            "surge_pct": surge_m["pct_change"],
                            "bottleneck_score": bn_m["bottleneck_score"],
                            "queue_length": people_m["queue_length"],
                            "avg_dwell_sec": mov_m["avg_dwell_sec"],
                            "risk_score": risk_m["risk_score"],
                            "risk_level": risk_m["risk_level"],
                            "data_quality": quality_m["quality_label"],
                        }
                    )
                    cam_status = "FROZEN" if quality_m["frozen"] else ("BLOCKED" if quality_m["blocked"] else ("BLURRED" if quality_m["blurred"] else ("LOW_LIGHT" if quality_m["low_light"] else "PROCESSING")))
                    self.storage.update_camera_runtime(self.camera_id, cam_status, last_frame_ts=utc_now_iso(), quality=quality_m)

                elapsed = max(time.time() - t0, 1e-3)
                fps = round(1.0 / elapsed, 1)

                with self._lock:
                    self.state = {
                        "camera_id": self.camera_id,
                        "processing_status": "PROCESSING",
                        "fps": fps,
                        "frame_index": frame_idx,
                        "detector_device": self.detector.device,
                        "detector_error": self.detector.load_error or "",
                        "people": people_m,
                        "movement": {k: v for k, v in mov_m.items() if k not in ("vectors", "flow_mag", "flow_vec")},
                        "counterflow": cf_m,
                        "surge": surge_m,
                        "bottleneck": bn_m,
                        "behaviour": beh_m,
                        "risk": risk_m,
                        "quality": quality_m,
                        "tracks": [
                            {
                                "track_id": o["track_id"],
                                "speed_px_sec": o.get("speed_px_sec", 0.0),
                                "angle_deg": o.get("angle_deg"),
                                "dwell_sec": o.get("dwell_sec", 0.0),
                                "confidence": o.get("confidence", 0.0),
                            }
                            for o in tracked[:40]
                        ],
                        "error": self.detector.load_error or "",
                    }

                sleep_rem = target_dt - (time.time() - t0)
                if sleep_rem > 0:
                    time.sleep(sleep_rem)
        finally:
            cap.release()

    def _evaluate_alerts(
        self,
        cam_cfg: Dict[str, Any],
        ghat_cfg: Dict[str, Any],
        people_m: Dict[str, Any],
        cf_m: Dict[str, Any],
        surge_m: Dict[str, Any],
        bn_m: Dict[str, Any],
        beh_m: Dict[str, Any],
        quality_m: Dict[str, Any],
        risk_m: Dict[str, Any],
        raw_frame: np.ndarray,
    ) -> None:
        ghat_id = cam_cfg.get("ghat_id", "")
        ghat_name = ghat_cfg.get("name", ghat_id)
        zone = cam_cfg.get("zone_name", cam_cfg.get("name", self.camera_id))

        # Camera maintenance / low visibility alerts
        if quality_m["frozen"] or quality_m["blocked"]:
            self.alert_manager.create_alert(
                ghat_id=ghat_id,
                ghat_name=ghat_name,
                camera_id=self.camera_id,
                detection_type="CAMERA_FAILURE",
                risk_level="WARNING",
                affected_region=zone,
                snapshot_path=self.latest_snapshot_path,
                evidence={"issues": quality_m["issues"], "quality": quality_m},
            )
            return

        if quality_m["blurred"] or quality_m["low_light"]:
            self.alert_manager.create_alert(
                ghat_id=ghat_id,
                ghat_name=ghat_name,
                camera_id=self.camera_id,
                detection_type="LOW_VISIBILITY",
                risk_level="WARNING",
                affected_region=zone,
                snapshot_path=self.latest_snapshot_path,
                evidence={"issues": quality_m["issues"], "brightness": quality_m["brightness"], "sharpness": quality_m["sharpness"], "note": "Low visibility only; not treated as a crowd emergency."},
            )

        def _trigger_with_evidence(det_type: str, r_level: str, evidence: Dict[str, Any], hm_mode: str = "risk") -> None:
            hm_path = self.heatmap.save_snapshot(self.camera_id, mode=hm_mode, window_sec=60.0)
            alert = self.alert_manager.create_alert(
                ghat_id=ghat_id,
                ghat_name=ghat_name,
                camera_id=self.camera_id,
                detection_type=det_type,
                risk_level=r_level,
                affected_region=zone,
                crowd_count=people_m["current_count"],
                heatmap_path=hm_path,
                snapshot_path=self.latest_snapshot_path,
                evidence=evidence,
            )
            if alert:
                self.incident_recorder.record_incident(alert, self.clip_buffer, risk_m, raw_snapshot=raw_frame)

        if cf_m["status"] in ("WARNING", "CRITICAL"):
            _trigger_with_evidence("COUNTER_FLOW", cf_m["status"], cf_m, hm_mode="flow")

        if surge_m["status"] in ("WARNING", "CRITICAL"):
            _trigger_with_evidence("SUDDEN_SURGE", surge_m["status"], surge_m, hm_mode="flow")

        if bn_m["status"] in ("WARNING", "CRITICAL"):
            _trigger_with_evidence("BOTTLENECK", bn_m["status"], bn_m, hm_mode="density")

        if people_m["occupancy_threshold_pct"] >= 85.0:
            _trigger_with_evidence(
                "CROWD_ACCUMULATION",
                "CRITICAL" if people_m["occupancy_threshold_pct"] >= 100.0 else "WARNING",
                {"occupancy_threshold_pct": people_m["occupancy_threshold_pct"], "count": people_m["current_count"]},
                hm_mode="density",
            )

        if beh_m["indicators"]:
            _trigger_with_evidence(
                "BEHAVIOUR_INDICATOR",
                "WARNING",
                {"indicators": beh_m["indicators"], "requires_operator_verification": True},
                hm_mode="risk",
            )


class CameraManager:
    """Coordinates all CameraWorker instances and provides cross-camera / ghat aggregates."""

    def __init__(
        self,
        storage: StorageManager,
        detector: PersonDetector,
        alert_manager: AlertManager,
        incident_recorder: IncidentRecorder,
    ) -> None:
        self.storage = storage
        self.detector = detector
        self.alert_manager = alert_manager
        self.incident_recorder = incident_recorder
        self.workers: Dict[str, CameraWorker] = {}
        self._lock = threading.Lock()
        self._sync_workers()

    def _sync_workers(self) -> None:
        with self._lock:
            for cam in self.storage.list_cameras():
                cid = cam["camera_id"]
                if cid not in self.workers:
                    self.workers[cid] = CameraWorker(
                        cid, self.detector, self.storage, self.alert_manager, self.incident_recorder
                    )

    def get_worker(self, camera_id: str) -> CameraWorker:
        self._sync_workers()
        with self._lock:
            if camera_id not in self.workers:
                self.workers[camera_id] = CameraWorker(
                    camera_id, self.detector, self.storage, self.alert_manager, self.incident_recorder
                )
            return self.workers[camera_id]

    def start_camera(self, camera_id: str, source_type: str, source_uri: str, loop_video: bool = True) -> Dict[str, Any]:
        cam = self.storage.get_camera(camera_id)
        if not cam:
            raise ValueError(f"Unknown camera {camera_id}")
        cam["source_type"] = source_type
        cam["source_uri"] = source_uri
        self.storage.upsert_camera(cam)
        worker = self.get_worker(camera_id)
        worker.start(source_type, source_uri, loop_video=loop_video)
        return {"started": True, "camera_id": camera_id, "source_type": source_type, "source_uri": source_uri}

    def pause_camera(self, camera_id: str) -> None:
        self.get_worker(camera_id).pause()

    def resume_camera(self, camera_id: str) -> None:
        self.get_worker(camera_id).resume()

    def stop_camera(self, camera_id: str) -> None:
        self.get_worker(camera_id).stop()

    def get_all_states(self) -> Dict[str, Dict[str, Any]]:
        self._sync_workers()
        return {cid: w.get_snapshot_state() for cid, w in self.workers.items()}

    def stop_all(self) -> None:
        for w in self.workers.values():
            w.stop()
