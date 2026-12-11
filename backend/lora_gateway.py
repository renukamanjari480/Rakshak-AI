"""Modular LoRa gateway integration supporting physical serial hardware and clearly labeled laptop simulation."""

from __future__ import annotations

import math
import random
import threading
import time
from collections import deque
from typing import Any, Deque, Dict, List, Optional

from backend.alert_manager import AlertManager
from backend.storage import StorageManager, utc_now_iso


class LoRaGatewayManager:
    """Receives low-bandwidth telemetry packets (no video) from physical serial LoRa or simulated gateways."""

    def __init__(self, storage: StorageManager, alert_manager: AlertManager) -> None:
        self.storage = storage
        self.alert_manager = alert_manager
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._packet_log: Deque[Dict[str, Any]] = deque(maxlen=100)
        self._paused_sensors: set[str] = set()
        self._disconnected_gateways: set[str] = set()
        self._injected_spikes: Dict[str, float] = {}
        self._serial_handles: Dict[str, Any] = {}
        self._serial_errors: Dict[str, str] = {}
        self._lock = threading.Lock()

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        for h in self._serial_handles.values():
            try:
                h.close()
            except Exception:
                pass
        self._serial_handles.clear()

    def simulate_sensor_timeout(self, sensor_id: str, paused: bool) -> None:
        with self._lock:
            if paused:
                self._paused_sensors.add(sensor_id)
            else:
                self._paused_sensors.discard(sensor_id)

    def simulate_gateway_disconnect(self, gateway_id: str, disconnected: bool) -> None:
        with self._lock:
            if disconnected:
                self._disconnected_gateways.add(gateway_id)
                self.storage.update_gateway_status(gateway_id, "OFFLINE", inc_packets=0)
            else:
                self._disconnected_gateways.discard(gateway_id)
                self.storage.update_gateway_status(gateway_id, "ONLINE", inc_packets=0)

    def inject_sensor_value(self, sensor_id: str, value: float) -> None:
        with self._lock:
            self._injected_spikes[sensor_id] = float(value)

    def get_packet_log(self, limit: int = 40) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._packet_log)[:limit]

    def get_hardware_diagnostics(self) -> Dict[str, Any]:
        ports = []
        try:
            from serial.tools import list_ports
            ports = [{"device": p.device, "description": p.description} for p in list_ports.comports()]
        except Exception:
            ports = []
        return {"available_serial_ports": ports, "serial_errors": dict(self._serial_errors)}

    def _read_serial_packet(self, gw: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        gw_id = gw["gateway_id"]
        port = gw.get("serial_port") or ""
        if not port:
            self._serial_errors[gw_id] = "No serial port configured."
            return None
        try:
            import serial
            handle = self._serial_handles.get(gw_id)
            if handle is None or not handle.is_open:
                handle = serial.Serial(port, int(gw.get("baud_rate", 115200)), timeout=0.2)
                self._serial_handles[gw_id] = handle
                self._serial_errors.pop(gw_id, None)
            line = handle.readline().decode("utf-8", errors="ignore").strip()
            if not line:
                return None
            # Expected CSV packet: SEN_ID,VALUE,BATTERY_PCT,EMERGENCY_FLAG
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 2:
                return {
                    "sensor_id": parts[0],
                    "value": float(parts[1]),
                    "battery_pct": float(parts[2]) if len(parts) > 2 else 95.0,
                    "emergency": int(parts[3]) if len(parts) > 3 else 0,
                    "is_simulated": False,
                }
        except Exception as exc:
            self._serial_errors[gw_id] = str(exc)
            self.storage.update_gateway_status(gw_id, "HARDWARE_ERROR", inc_packets=0)
        return None

    def _generate_simulated_value(self, sensor: Dict[str, Any], t_now: float) -> float:
        sid = sensor["sensor_id"]
        if sid in self._injected_spikes:
            return self._injected_spikes.pop(sid)
        stype = sensor["sensor_type"]
        phase = sum(ord(c) for c in sid) % 10
        wave = math.sin(t_now / 18.0 + phase)
        if stype == "temperature":
            return round(29.5 + 2.2 * wave + random.uniform(-0.2, 0.2), 1)
        if stype == "humidity":
            return round(64.0 + 5.0 * wave + random.uniform(-0.5, 0.5), 1)
        if stype == "air_quality":
            return round(58.0 + 12.0 * wave + random.uniform(-2.0, 2.0), 1)
        return round(68.0 + 6.0 * wave + random.uniform(-1.0, 1.0), 1)

    def _loop(self) -> None:
        while self._running:
            try:
                sys_cfg = self.storage.get_setting("system")
                is_offline = bool(sys_cfg.get("offline_mode", False))
                sync_state = "PENDING_SYNC" if is_offline else "SYNCED"

                gateways = {g["gateway_id"]: g for g in self.storage.list_gateways()}
                ghats = {g["ghat_id"]: g["name"] for g in self.storage.list_ghats()}
                sensors = self.storage.list_sensors()
                t_now = time.time()

                for gw_id, gw in gateways.items():
                    if gw_id in self._disconnected_gateways:
                        self.storage.update_gateway_status(gw_id, "OFFLINE", inc_packets=0)
                        self.alert_manager.create_alert(
                            ghat_id=gw["ghat_id"],
                            ghat_name=ghats.get(gw["ghat_id"], gw["ghat_id"]),
                            gateway_id=gw_id,
                            detection_type="LORA_GATEWAY_FAILURE",
                            risk_level="WARNING",
                            affected_region=gw["name"],
                            evidence={"gateway_id": gw_id, "mode": gw["mode"], "status": "OFFLINE"},
                        )
                    elif gw.get("mode") == "serial_hardware":
                        pkt = self._read_serial_packet(gw)
                        if pkt:
                            # Match sensor and persist real hardware reading
                            for s in sensors:
                                if s["sensor_id"] == pkt["sensor_id"]:
                                    health = "OK"
                                    if (s["expected_max"] is not None and pkt["value"] > s["expected_max"]) or (
                                        s["expected_min"] is not None and pkt["value"] < s["expected_min"]
                                    ):
                                        health = "WARNING"
                                    self.storage.record_sensor_reading(
                                        s["sensor_id"],
                                        gw_id,
                                        s["ghat_id"],
                                        pkt["value"],
                                        s["unit"],
                                        pkt["battery_pct"],
                                        False,
                                        health,
                                        sync_state,
                                    )
                                    self.storage.update_gateway_status(gw_id, "ONLINE", inc_packets=1)
                                    self._log_packet(gw_id, s["sensor_id"], s["ghat_id"], pkt["value"], s["unit"], pkt["battery_pct"], False)

                for s in sensors:
                    gw = gateways.get(s["gateway_id"])
                    if not gw:
                        continue
                    if gw["gateway_id"] in self._disconnected_gateways or s["sensor_id"] in self._paused_sensors:
                        continue
                    if gw.get("mode") != "simulated":
                        continue

                    val = self._generate_simulated_value(s, t_now)
                    batt = round(max(15.0, float(s.get("battery_pct", 95.0)) - random.uniform(0.0, 0.01)), 1)
                    health = "OK"
                    if (s["expected_max"] is not None and val > float(s["expected_max"])) or (
                        s["expected_min"] is not None and val < float(s["expected_min"])
                    ):
                        health = "WARNING"

                    self.storage.record_sensor_reading(
                        s["sensor_id"],
                        gw["gateway_id"],
                        s["ghat_id"],
                        val,
                        s["unit"],
                        batt,
                        True,
                        health,
                        sync_state,
                    )
                    self.storage.update_gateway_status(gw["gateway_id"], "ONLINE", inc_packets=1)
                    self._log_packet(gw["gateway_id"], s["sensor_id"], s["ghat_id"], val, s["unit"], batt, True)
            except Exception:
                pass
            time.sleep(3.5)

    def _log_packet(
        self,
        gateway_id: str,
        sensor_id: str,
        ghat_id: str,
        value: float,
        unit: str,
        battery_pct: float,
        is_simulated: bool,
    ) -> None:
        with self._lock:
            self._packet_log.appendleft(
                {
                    "timestamp": utc_now_iso(),
                    "gateway_id": gateway_id,
                    "sensor_id": sensor_id,
                    "ghat_id": ghat_id,
                    "reading": f"{value} {unit}",
                    "battery_pct": battery_pct,
                    "source": "SIMULATED" if is_simulated else "HARDWARE_SERIAL",
                    "payload_bytes": 24,
                }
            )
