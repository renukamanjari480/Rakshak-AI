"""End-to-end backend and API verification suite for RAKSHAK AI."""

from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

import cv2
import numpy as np
from fastapi.testclient import TestClient

from backend.alert_manager import AlertManager
from backend.bottleneck import BottleneckDetector
from backend.counterflow import CounterFlowDetector
from backend.detection import PersonDetector, assess_frame_quality
from backend.movement import MovementAnalyzer
from backend.offline_manager import OfflineManager
from backend.people_count import PeopleCounter
from backend.risk_engine import RiskEngine
from backend.storage import StorageManager
from backend.surge import SurgeDetector
from backend.tracking import PersonTracker


BASE_DIR = Path(__file__).resolve().parent.parent


class TestRakshakPipeline(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "test_rakshak.db"
        self.storage = StorageManager(db_path=self.db_path)
        self.alerts = AlertManager(self.storage, cooldown_sec=1.0)
        self.thresholds = self.storage.get_setting("thresholds")

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_storage_seed_and_backup(self):
        self.assertGreaterEqual(len(self.storage.list_ghats()), 4)
        self.assertGreaterEqual(len(self.storage.list_cameras()), 5)
        self.assertGreaterEqual(len(self.storage.list_gateways()), 3)
        self.assertGreaterEqual(len(self.storage.list_sensors()), 7)

    def test_real_yolo_detection_and_bytetrack_on_sample_video(self):
        sample = BASE_DIR / "videos" / "sample_normal_crowd.avi"
        self.assertTrue(sample.exists(), "sample_normal_crowd.avi must exist")
        det = PersonDetector()
        tracker = PersonTracker(frame_rate=15)
        mov = MovementAnalyzer()
        cnt = PeopleCounter()

        cap = cv2.VideoCapture(str(sample))
        total_dets = 0
        tracked_ids = set()
        for i in range(25):
            ok, fr = cap.read()
            if not ok:
                break
            ds = det.detect(fr, conf_threshold=0.35)
            total_dets += len(ds)
            tracks = tracker.update(ds, frame=fr)
            for t in tracks:
                tracked_ids.add(t["track_id"])
            m = mov.update(tracks, time.time() + i * 0.1, fr.shape, frame_bgr=fr)
            p = cnt.update(tracks, fr.shape, {"p1": [0.1, 0.5], "p2": [0.9, 0.5], "in_direction": [0, 1]})
            self.assertGreaterEqual(p["current_count"], 0)
            self.assertIn("avg_speed_px_sec", m)
        cap.release()

        self.assertGreater(total_dets, 10, "YOLO must detect real pedestrians in sample_normal_crowd.avi")
        self.assertGreater(len(tracked_ids), 0, "ByteTrack must assign tracking IDs")

    def test_counterflow_detector_positive_and_negative(self):
        cf = CounterFlowDetector()
        # Normal unidirectional flow -> should stay NORMAL
        for s in range(6):
            vecs = [{"track_id": i, "angle": 10.0, "speed": 30.0, "in_roi": True} for i in range(6)]
            res = cf.update(vecs, 10.0, 1000.0 + s * 0.6, self.thresholds)
        self.assertEqual(res["status"], "NORMAL")

        # Persistent opposing flow (3 of 6 moving 180 deg) -> WARNING/CRITICAL
        for s in range(6):
            vecs = [{"track_id": i, "angle": (10.0 if i < 3 else 190.0), "speed": 35.0, "in_roi": True} for i in range(6)]
            res = cf.update(vecs, 10.0, 1010.0 + s * 0.6, self.thresholds)
        self.assertIn(res["status"], ("WARNING", "CRITICAL"))
        self.assertGreaterEqual(res["opposing_pct"], 40.0)

    def test_surge_detector(self):
        sg = SurgeDetector()
        # Establish calm baseline ~22 px/s
        for s in range(15):
            vecs = [{"track_id": i, "speed": 22.0} for i in range(6)]
            res = sg.update(vecs, 1000.0 + s * 0.4, self.thresholds)
            self.assertEqual(res["status"], "NORMAL")

        # Sudden surge to 95 px/s for > 1.5s
        for s in range(8):
            vecs = [{"track_id": i, "speed": 95.0} for i in range(6)]
            res = sg.update(vecs, 1010.0 + s * 0.4, self.thresholds)
        self.assertIn(res["status"], ("WARNING", "CRITICAL"))
        self.assertGreater(res["pct_change"], 100.0)

    def test_bottleneck_detector(self):
        bn = BottleneckDetector()
        objs = [{"track_id": i, "in_roi": True, "speed_px_sec": 6.0} for i in range(8)]
        pm = {"inflow": 10, "outflow": 2, "net_accumulation": 8}
        for s in range(8):
            res = bn.update(objs, pm, 2000.0 + s * 0.6, self.thresholds)
        self.assertIn(res["status"], ("WARNING", "CRITICAL"))
        self.assertGreater(res["bottleneck_score"], 50.0)

    def test_quality_checks_do_not_fake_crowd_emergency(self):
        dark = np.zeros((360, 640, 3), dtype=np.uint8)
        q, _, _ = assess_frame_quality(dark, None, 100.0, 101.0, self.thresholds)
        self.assertTrue(q["blocked"])
        self.assertEqual(q["quality_label"], "POOR")

        re = RiskEngine()
        risk = re.evaluate(
            100.0,
            {"current_count": 0, "occupancy_threshold_pct": 0.0, "net_accumulation": 0},
            {"avg_speed_px_sec": 0.0},
            {"status": "NORMAL", "opposing_pct": 0.0},
            {"status": "NORMAL", "speed_ratio": 1.0, "people_involved": 0},
            {"status": "NORMAL", "bottleneck_score": 0.0, "congestion_duration_sec": 0.0},
            {"behaviour_score": 0.0, "indicators": []},
            q,
            [],
            self.thresholds,
        )
        self.assertEqual(risk["risk_level"], "NORMAL")

    def test_offline_sync_deduplication(self):
        om = OfflineManager(self.storage, self.alerts)
        om.set_mode(True)
        a1 = self.alerts.create_alert(
            ghat_id="ghat-rmv",
            ghat_name="Rajamahendravaram Main Ghat",
            camera_id="CAM-RMV-01",
            detection_type="BOTTLENECK",
            risk_level="WARNING",
            affected_region="Main Bathing Steps",
            evidence={"test": True},
            custom_dedup="dedup-test-1",
        )
        self.assertIsNotNone(a1)
        # Duplicate key must not create duplicate alert
        a2 = self.alerts.create_alert(
            ghat_id="ghat-rmv",
            ghat_name="Rajamahendravaram Main Ghat",
            camera_id="CAM-RMV-01",
            detection_type="BOTTLENECK",
            risk_level="WARNING",
            affected_region="Main Bathing Steps",
            evidence={"test": True},
            custom_dedup="dedup-test-1",
        )
        self.assertIsNone(a2)
        pending = self.storage.count_pending_sync()
        self.assertGreaterEqual(pending["pending_alerts"], 1)

        sync_res = om.set_mode(False)
        self.assertEqual(sync_res["pending_alerts"], 0)

    def test_fastapi_endpoints(self):
        import app as rakshak_app
        client = TestClient(rakshak_app.app)
        self.assertEqual(client.get("/").status_code, 200)
        self.assertEqual(client.get("/api/system/overview").status_code, 200)
        self.assertEqual(client.get("/api/twin").status_code, 200)
        self.assertEqual(client.get("/api/cameras").status_code, 200)
        self.assertEqual(client.get("/api/alerts").status_code, 200)
        self.assertEqual(client.get("/api/lora/status").status_code, 200)
        self.assertEqual(client.get("/api/analytics").status_code, 200)
        self.assertEqual(client.get("/api/analytics/export/csv").status_code, 200)
        self.assertEqual(client.get("/api/analytics/export/pdf").status_code, 200)
        self.assertEqual(client.get("/api/settings").status_code, 200)

        ov = client.get("/api/system/overview").json()
        self.assertIn("server_timestamp", ov["kpis"])
        self.assertIn("siren_active", ov["kpis"])
        g0 = ov["ghats"][0]
        for field in ("crowd_count", "inflow", "outflow", "occupancy_pct", "risk_probability_pct", "what_to_do", "last_updated"):
            self.assertIn(field, g0)
        pol = client.post(f"/api/ghats/{g0['ghat_id']}/notify-police", json={"reason": "Test prior notice"})
        self.assertEqual(pol.status_code, 200)
        self.assertTrue(pol.json()["notified"])

        cmp_res = client.get("/api/cameras/compare")
        self.assertEqual(cmp_res.status_code, 200)
        cmp_data = cmp_res.json()
        self.assertGreaterEqual(len(cmp_data["cameras"]), 4)
        self.assertIn("comparison_summary", cmp_data)
        self.assertIn("interpretation", cmp_data["cameras"][0])
        self.assertIn("risk_probability_pct", cmp_data["cameras"][0])

        smap = client.get("/api/cameras/CAM-RMV-01/heatmap?mode=density&window_sec=60&view_mode=spatial_map")
        self.assertEqual(smap.status_code, 200)
        self.assertGreater(len(smap.content), 2000)

        disp = client.post("/api/cameras/CAM-RMV-01/send-heatmap", json={"mode": "density", "window_sec": 60.0})
        self.assertEqual(disp.status_code, 200)
        self.assertTrue(disp.json()["sent"])
        cc = client.get("/api/control-center/heatmaps").json()
        self.assertGreaterEqual(len(cc["dispatches"]), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
