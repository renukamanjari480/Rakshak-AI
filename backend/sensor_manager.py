"""Sensor health monitoring, timeout detection, and physical inspection alerts."""

from __future__ import annotations

import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from backend.alert_manager import AlertManager
from backend.storage import StorageManager


class SensorManager:
    """Monitors sensor heartbeats and triggers SENSOR_FAILURE alerts when readings time out."""

    def __init__(self, storage: StorageManager, alert_manager: AlertManager) -> None:
        self.storage = storage
        self.alert_manager = alert_manager
        self._running = False
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._watchdog_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False

    def check_timeouts(self) -> List[Dict[str, Any]]:
        thresholds = self.storage.get_setting("thresholds")
        timeout_sec = float(thresholds.get("sensor_timeout_sec", 20.0))
        ghats = {g["ghat_id"]: g["name"] for g in self.storage.list_ghats()}
        sensors = self.storage.list_sensors()
        now = time.time()
        timed_out: List[Dict[str, Any]] = []

        for s in sensors:
            last_upd = s.get("last_update")
            if not last_upd:
                continue
            try:
                last_epoch = datetime.fromisoformat(last_upd).timestamp()
            except Exception:
                continue

            age = now - last_epoch
            if age > timeout_sec:
                if s.get("health") != "NOT_RESPONDING":
                    self.storage.update_sensor_health(s["sensor_id"], "NOT_RESPONDING")
                timed_out.append(s)
                self.alert_manager.create_alert(
                    ghat_id=s["ghat_id"],
                    ghat_name=ghats.get(s["ghat_id"], s["ghat_id"]),
                    sensor_id=s["sensor_id"],
                    gateway_id=s["gateway_id"],
                    detection_type="SENSOR_FAILURE",
                    risk_level="WARNING",
                    affected_region=s["zone_name"],
                    evidence={
                        "sensor_id": s["sensor_id"],
                        "sensor_type": s["sensor_type"],
                        "last_reading": s.get("last_reading"),
                        "unit": s.get("unit"),
                        "last_update": last_upd,
                        "timeout_sec": timeout_sec,
                        "is_simulated": s.get("is_simulated", True),
                        "note": "Not Responding — requires physical inspection (not a crowd emergency).",
                    },
                )
        return timed_out

    def _watchdog_loop(self) -> None:
        # Allow LoRaGatewayManager to publish initial heartbeats on startup
        time.sleep(5.0)
        while self._running:
            try:
                self.check_timeouts()
                self.alert_manager.check_escalations()
            except Exception:
                pass
            time.sleep(3.0)
