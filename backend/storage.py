"""SQLite storage, configuration persistence, backup/recovery, and audit logging for RAKSHAK AI."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
CONFIG_PATH = BASE_DIR / "config" / "default_config.json"
DB_PATH = DATA_DIR / "rakshak.db"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class StorageManager:
    """Thread-safe SQLite persistence layer for all RAKSHAK AI modules."""

    def __init__(self, db_path: Path = DB_PATH, config_path: Path = CONFIG_PATH):
        self.db_path = Path(db_path)
        self.config_path = Path(config_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_db()
        self._seed_defaults()

    @contextmanager
    def _conn(self):
        with self._lock:
            conn = sqlite3.connect(str(self.db_path), check_same_thread=False, timeout=30.0)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def _init_db(self) -> None:
        with self._conn() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS ghats (
                    ghat_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    name_te TEXT,
                    is_demo_profile INTEGER DEFAULT 1,
                    estimated_capacity INTEGER NOT NULL,
                    operational_threshold INTEGER NOT NULL,
                    twin_bounds_json TEXT NOT NULL,
                    zones_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS pathways (
                    pathway_id TEXT PRIMARY KEY,
                    from_zone TEXT NOT NULL,
                    to_zone TEXT NOT NULL,
                    name TEXT NOT NULL,
                    is_narrow INTEGER DEFAULT 0,
                    alt_routes_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS cameras (
                    camera_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    ghat_id TEXT NOT NULL,
                    zone_id TEXT,
                    zone_name TEXT,
                    location_desc TEXT,
                    source_type TEXT DEFAULT 'unassigned',
                    source_uri TEXT DEFAULT '',
                    enabled INTEGER DEFAULT 1,
                    conf_threshold REAL DEFAULT 0.35,
                    roi_polygon_json TEXT NOT NULL,
                    counting_line_json TEXT NOT NULL,
                    twin_pos_json TEXT NOT NULL,
                    status TEXT DEFAULT 'IDLE',
                    last_frame_ts TEXT,
                    quality_json TEXT
                );

                CREATE TABLE IF NOT EXISTS lora_gateways (
                    gateway_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    ghat_id TEXT NOT NULL,
                    mode TEXT DEFAULT 'simulated',
                    serial_port TEXT,
                    baud_rate INTEGER DEFAULT 115200,
                    frequency_mhz REAL DEFAULT 865.4,
                    status TEXT DEFAULT 'ONLINE',
                    last_heartbeat TEXT,
                    packets_received INTEGER DEFAULT 0,
                    twin_pos_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sensors (
                    sensor_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    sensor_type TEXT NOT NULL,
                    unit TEXT NOT NULL,
                    gateway_id TEXT NOT NULL,
                    ghat_id TEXT NOT NULL,
                    zone_name TEXT NOT NULL,
                    expected_min REAL,
                    expected_max REAL,
                    battery_pct REAL DEFAULT 95.0,
                    is_simulated INTEGER DEFAULT 1,
                    last_reading REAL,
                    last_update TEXT,
                    health TEXT DEFAULT 'OK',
                    twin_pos_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sensor_readings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    sensor_id TEXT NOT NULL,
                    gateway_id TEXT NOT NULL,
                    ghat_id TEXT NOT NULL,
                    value REAL NOT NULL,
                    unit TEXT NOT NULL,
                    battery_pct REAL,
                    is_simulated INTEGER DEFAULT 1,
                    sync_state TEXT DEFAULT 'SYNCED'
                );

                CREATE TABLE IF NOT EXISTS alerts (
                    alert_id TEXT PRIMARY KEY,
                    timestamp TEXT NOT NULL,
                    ts_epoch REAL NOT NULL,
                    ghat_id TEXT NOT NULL,
                    ghat_name TEXT NOT NULL,
                    camera_id TEXT,
                    sensor_id TEXT,
                    gateway_id TEXT,
                    detection_type TEXT NOT NULL,
                    risk_level TEXT NOT NULL,
                    affected_region TEXT,
                    crowd_count INTEGER,
                    evidence_json TEXT NOT NULL,
                    heatmap_path TEXT,
                    snapshot_path TEXT,
                    suggested_response_json TEXT NOT NULL,
                    connectivity_mode TEXT NOT NULL,
                    status TEXT DEFAULT 'ACTIVE',
                    operator_notes TEXT DEFAULT '',
                    escalated INTEGER DEFAULT 0,
                    escalated_to TEXT,
                    sync_state TEXT DEFAULT 'SYNCED',
                    dedup_key TEXT UNIQUE
                );

                CREATE TABLE IF NOT EXISTS incidents (
                    incident_id TEXT PRIMARY KEY,
                    alert_id TEXT NOT NULL,
                    camera_id TEXT NOT NULL,
                    ghat_id TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    pre_clip_path TEXT,
                    post_clip_path TEXT,
                    full_clip_path TEXT,
                    heatmap_path TEXT,
                    snapshot_path TEXT,
                    evidence_json TEXT NOT NULL,
                    risk_assessment_json TEXT NOT NULL,
                    retention_days INTEGER DEFAULT 14
                );

                CREATE TABLE IF NOT EXISTS telemetry_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    ts_epoch REAL NOT NULL,
                    camera_id TEXT NOT NULL,
                    ghat_id TEXT NOT NULL,
                    people_count INTEGER NOT NULL,
                    inflow INTEGER DEFAULT 0,
                    outflow INTEGER DEFAULT 0,
                    net_accumulation INTEGER DEFAULT 0,
                    avg_speed REAL DEFAULT 0.0,
                    dominant_angle REAL DEFAULT 0.0,
                    counterflow_pct REAL DEFAULT 0.0,
                    surge_pct REAL DEFAULT 0.0,
                    bottleneck_score REAL DEFAULT 0.0,
                    queue_length INTEGER DEFAULT 0,
                    avg_dwell_sec REAL DEFAULT 0.0,
                    risk_score REAL DEFAULT 0.0,
                    risk_level TEXT DEFAULT 'NORMAL',
                    data_quality TEXT DEFAULT 'GOOD'
                );

                CREATE TABLE IF NOT EXISTS audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    user_role TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    action TEXT NOT NULL,
                    target TEXT NOT NULL,
                    details TEXT
                );

                CREATE TABLE IF NOT EXISTS sync_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    alerts_synced INTEGER DEFAULT 0,
                    readings_synced INTEGER DEFAULT 0,
                    status TEXT NOT NULL,
                    message TEXT
                );

                CREATE TABLE IF NOT EXISTS heatmap_dispatches (
                    dispatch_id TEXT PRIMARY KEY,
                    timestamp TEXT NOT NULL,
                    camera_id TEXT NOT NULL,
                    ghat_id TEXT NOT NULL,
                    ghat_name TEXT NOT NULL,
                    heatmap_mode TEXT NOT NULL,
                    window_sec REAL NOT NULL,
                    heatmap_path TEXT NOT NULL,
                    people_count INTEGER DEFAULT 0,
                    inflow INTEGER DEFAULT 0,
                    outflow INTEGER DEFAULT 0,
                    occupancy_pct REAL DEFAULT 0.0,
                    risk_probability_pct REAL DEFAULT 0.0,
                    risk_level TEXT DEFAULT 'NORMAL',
                    interpretation TEXT,
                    sent_by TEXT DEFAULT 'Operator'
                );

                CREATE INDEX IF NOT EXISTS idx_telemetry_cam_ts ON telemetry_history(camera_id, ts_epoch);
                CREATE INDEX IF NOT EXISTS idx_telemetry_ghat_ts ON telemetry_history(ghat_id, ts_epoch);
                CREATE INDEX IF NOT EXISTS idx_alerts_ts ON alerts(ts_epoch);
                CREATE INDEX IF NOT EXISTS idx_sensor_readings_ts ON sensor_readings(sensor_id, ts);
                """
            )

    def _seed_defaults(self) -> None:
        if not self.config_path.exists():
            return
        with open(self.config_path, "r", encoding="utf-8") as f:
            cfg = json.load(f)

        now = utc_now_iso()
        with self._conn() as conn:
            for section in ("system", "thresholds"):
                existing = conn.execute(
                    "SELECT key FROM settings WHERE key = ?", (section,)
                ).fetchone()
                if not existing and section in cfg:
                    conn.execute(
                        "INSERT INTO settings (key, value_json, updated_at) VALUES (?, ?, ?)",
                        (section, json.dumps(cfg[section]), now),
                    )

            if conn.execute("SELECT COUNT(*) FROM ghats").fetchone()[0] == 0:
                for g in cfg.get("ghats", []):
                    conn.execute(
                        """INSERT INTO ghats
                           (ghat_id, name, name_te, is_demo_profile, estimated_capacity, operational_threshold, twin_bounds_json, zones_json)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            g["ghat_id"],
                            g["name"],
                            g.get("name_te", g["name"]),
                            1 if g.get("is_demo_profile", True) else 0,
                            g["estimated_capacity"],
                            g["operational_threshold"],
                            json.dumps(g["twin_bounds"]),
                            json.dumps(g["zones"]),
                        ),
                    )

            if conn.execute("SELECT COUNT(*) FROM pathways").fetchone()[0] == 0:
                for p in cfg.get("pathways", []):
                    conn.execute(
                        """INSERT INTO pathways (pathway_id, from_zone, to_zone, name, is_narrow, alt_routes_json)
                           VALUES (?, ?, ?, ?, ?, ?)""",
                        (
                            p["id"],
                            p["from_zone"],
                            p["to_zone"],
                            p["name"],
                            1 if p.get("is_narrow") else 0,
                            json.dumps(p.get("alt_routes", [])),
                        ),
                    )

            if conn.execute("SELECT COUNT(*) FROM cameras").fetchone()[0] == 0:
                for c in cfg.get("cameras", []):
                    conn.execute(
                        """INSERT INTO cameras
                           (camera_id, name, ghat_id, zone_id, zone_name, location_desc, source_type, source_uri,
                            enabled, conf_threshold, roi_polygon_json, counting_line_json, twin_pos_json, status)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            c["camera_id"],
                            c["name"],
                            c["ghat_id"],
                            c.get("zone_id", ""),
                            c.get("zone_name", ""),
                            c.get("location_desc", ""),
                            c.get("source_type", "unassigned"),
                            c.get("source_uri", ""),
                            1 if c.get("enabled", True) else 0,
                            c.get("conf_threshold", 0.35),
                            json.dumps(c.get("roi_polygon", [])),
                            json.dumps(c.get("counting_line", {})),
                            json.dumps(c.get("twin_pos", [100, 100])),
                            "IDLE",
                        ),
                    )

            if conn.execute("SELECT COUNT(*) FROM lora_gateways").fetchone()[0] == 0:
                for gw in cfg.get("lora_gateways", []):
                    conn.execute(
                        """INSERT INTO lora_gateways
                           (gateway_id, name, ghat_id, mode, serial_port, baud_rate, frequency_mhz, status, last_heartbeat, twin_pos_json)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            gw["gateway_id"],
                            gw["name"],
                            gw["ghat_id"],
                            gw.get("mode", "simulated"),
                            gw.get("serial_port", ""),
                            gw.get("baud_rate", 115200),
                            gw.get("frequency_mhz", 865.4),
                            "ONLINE",
                            now,
                            json.dumps(gw.get("twin_pos", [100, 100])),
                        ),
                    )

            if conn.execute("SELECT COUNT(*) FROM sensors").fetchone()[0] == 0:
                for s in cfg.get("sensors", []):
                    conn.execute(
                        """INSERT INTO sensors
                           (sensor_id, name, sensor_type, unit, gateway_id, ghat_id, zone_name, expected_min, expected_max,
                            battery_pct, is_simulated, last_reading, last_update, health, twin_pos_json)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            s["sensor_id"],
                            s["name"],
                            s["sensor_type"],
                            s["unit"],
                            s["gateway_id"],
                            s["ghat_id"],
                            s["zone_name"],
                            s.get("expected_min"),
                            s.get("expected_max"),
                            96.0,
                            1,
                            None,
                            now,
                            "OK",
                            json.dumps(s.get("twin_pos", [100, 100])),
                        ),
                    )

    # ---- Settings ----
    def get_setting(self, key: str) -> Dict[str, Any]:
        with self._conn() as conn:
            row = conn.execute("SELECT value_json FROM settings WHERE key = ?", (key,)).fetchone()
            return json.loads(row["value_json"]) if row else {}

    def update_setting(self, key: str, patch: Dict[str, Any]) -> Dict[str, Any]:
        current = self.get_setting(key)
        current.update(patch)
        now = utc_now_iso()
        with self._conn() as conn:
            conn.execute(
                """INSERT INTO settings (key, value_json, updated_at) VALUES (?, ?, ?)
                   ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at""",
                (key, json.dumps(current), now),
            )
        return current

    # ---- Ghats & Pathways ----
    def list_ghats(self) -> List[Dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM ghats ORDER BY ghat_id").fetchall()
            out = []
            for r in rows:
                out.append(
                    {
                        "ghat_id": r["ghat_id"],
                        "name": r["name"],
                        "name_te": r["name_te"],
                        "is_demo_profile": bool(r["is_demo_profile"]),
                        "estimated_capacity": r["estimated_capacity"],
                        "operational_threshold": r["operational_threshold"],
                        "twin_bounds": json.loads(r["twin_bounds_json"]),
                        "zones": json.loads(r["zones_json"]),
                    }
                )
            return out

    def update_ghat_threshold(self, ghat_id: str, operational_threshold: int, estimated_capacity: Optional[int] = None) -> None:
        with self._conn() as conn:
            if estimated_capacity is not None:
                conn.execute(
                    "UPDATE ghats SET operational_threshold = ?, estimated_capacity = ? WHERE ghat_id = ?",
                    (operational_threshold, estimated_capacity, ghat_id),
                )
            else:
                conn.execute(
                    "UPDATE ghats SET operational_threshold = ? WHERE ghat_id = ?",
                    (operational_threshold, ghat_id),
                )

    def list_pathways(self) -> List[Dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM pathways ORDER BY pathway_id").fetchall()
            return [
                {
                    "id": r["pathway_id"],
                    "from_zone": r["from_zone"],
                    "to_zone": r["to_zone"],
                    "name": r["name"],
                    "is_narrow": bool(r["is_narrow"]),
                    "alt_routes": json.loads(r["alt_routes_json"]),
                }
                for r in rows
            ]

    # ---- Cameras ----
    def _row_to_camera(self, r: sqlite3.Row) -> Dict[str, Any]:
        return {
            "camera_id": r["camera_id"],
            "name": r["name"],
            "ghat_id": r["ghat_id"],
            "zone_id": r["zone_id"],
            "zone_name": r["zone_name"],
            "location_desc": r["location_desc"],
            "source_type": r["source_type"],
            "source_uri": r["source_uri"],
            "enabled": bool(r["enabled"]),
            "conf_threshold": r["conf_threshold"],
            "roi_polygon": json.loads(r["roi_polygon_json"]),
            "counting_line": json.loads(r["counting_line_json"]),
            "twin_pos": json.loads(r["twin_pos_json"]),
            "status": r["status"],
            "last_frame_ts": r["last_frame_ts"],
            "quality": json.loads(r["quality_json"]) if r["quality_json"] else {},
        }

    def list_cameras(self) -> List[Dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM cameras ORDER BY camera_id").fetchall()
            return [self._row_to_camera(r) for r in rows]

    def get_camera(self, camera_id: str) -> Optional[Dict[str, Any]]:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM cameras WHERE camera_id = ?", (camera_id,)).fetchone()
            return self._row_to_camera(row) if row else None

    def upsert_camera(self, cam: Dict[str, Any]) -> Dict[str, Any]:
        with self._conn() as conn:
            conn.execute(
                """INSERT INTO cameras
                   (camera_id, name, ghat_id, zone_id, zone_name, location_desc, source_type, source_uri,
                    enabled, conf_threshold, roi_polygon_json, counting_line_json, twin_pos_json, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(camera_id) DO UPDATE SET
                    name = excluded.name,
                    ghat_id = excluded.ghat_id,
                    zone_id = excluded.zone_id,
                    zone_name = excluded.zone_name,
                    location_desc = excluded.location_desc,
                    source_type = excluded.source_type,
                    source_uri = excluded.source_uri,
                    enabled = excluded.enabled,
                    conf_threshold = excluded.conf_threshold,
                    roi_polygon_json = excluded.roi_polygon_json,
                    counting_line_json = excluded.counting_line_json,
                    twin_pos_json = excluded.twin_pos_json""",
                (
                    cam["camera_id"],
                    cam["name"],
                    cam["ghat_id"],
                    cam.get("zone_id", ""),
                    cam.get("zone_name", ""),
                    cam.get("location_desc", ""),
                    cam.get("source_type", "unassigned"),
                    cam.get("source_uri", ""),
                    1 if cam.get("enabled", True) else 0,
                    float(cam.get("conf_threshold", 0.35)),
                    json.dumps(cam.get("roi_polygon", [[0.15, 0.2], [0.85, 0.2], [0.85, 0.85], [0.15, 0.85]])),
                    json.dumps(cam.get("counting_line", {"p1": [0.15, 0.52], "p2": [0.85, 0.52], "in_direction": [0, 1]})),
                    json.dumps(cam.get("twin_pos", [200, 180])),
                    cam.get("status", "IDLE"),
                ),
            )
        return self.get_camera(cam["camera_id"]) or cam

    def delete_camera(self, camera_id: str) -> None:
        with self._conn() as conn:
            conn.execute("DELETE FROM cameras WHERE camera_id = ?", (camera_id,))

    def update_camera_runtime(self, camera_id: str, status: str, last_frame_ts: Optional[str] = None, quality: Optional[Dict[str, Any]] = None) -> None:
        with self._conn() as conn:
            conn.execute(
                """UPDATE cameras SET status = ?, last_frame_ts = COALESCE(?, last_frame_ts),
                   quality_json = COALESCE(?, quality_json) WHERE camera_id = ?""",
                (status, last_frame_ts, json.dumps(quality) if quality is not None else None, camera_id),
            )

    # ---- LoRa Gateways & Sensors ----
    def list_gateways(self) -> List[Dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM lora_gateways ORDER BY gateway_id").fetchall()
            return [
                {
                    "gateway_id": r["gateway_id"],
                    "name": r["name"],
                    "ghat_id": r["ghat_id"],
                    "mode": r["mode"],
                    "serial_port": r["serial_port"],
                    "baud_rate": r["baud_rate"],
                    "frequency_mhz": r["frequency_mhz"],
                    "status": r["status"],
                    "last_heartbeat": r["last_heartbeat"],
                    "packets_received": r["packets_received"],
                    "twin_pos": json.loads(r["twin_pos_json"]),
                }
                for r in rows
            ]

    def upsert_gateway(self, gw: Dict[str, Any]) -> None:
        with self._conn() as conn:
            conn.execute(
                """INSERT INTO lora_gateways
                   (gateway_id, name, ghat_id, mode, serial_port, baud_rate, frequency_mhz, status, last_heartbeat, packets_received, twin_pos_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(gateway_id) DO UPDATE SET
                    name = excluded.name, ghat_id = excluded.ghat_id, mode = excluded.mode,
                    serial_port = excluded.serial_port, baud_rate = excluded.baud_rate,
                    frequency_mhz = excluded.frequency_mhz""",
                (
                    gw["gateway_id"],
                    gw["name"],
                    gw["ghat_id"],
                    gw.get("mode", "simulated"),
                    gw.get("serial_port", ""),
                    int(gw.get("baud_rate", 115200)),
                    float(gw.get("frequency_mhz", 865.4)),
                    gw.get("status", "ONLINE"),
                    gw.get("last_heartbeat", utc_now_iso()),
                    int(gw.get("packets_received", 0)),
                    json.dumps(gw.get("twin_pos", [150, 110])),
                ),
            )

    def update_gateway_status(self, gateway_id: str, status: str, inc_packets: int = 0) -> None:
        with self._conn() as conn:
            conn.execute(
                """UPDATE lora_gateways SET status = ?, last_heartbeat = ?, packets_received = packets_received + ?
                   WHERE gateway_id = ?""",
                (status, utc_now_iso(), inc_packets, gateway_id),
            )

    def list_sensors(self) -> List[Dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM sensors ORDER BY sensor_id").fetchall()
            return [
                {
                    "sensor_id": r["sensor_id"],
                    "name": r["name"],
                    "sensor_type": r["sensor_type"],
                    "unit": r["unit"],
                    "gateway_id": r["gateway_id"],
                    "ghat_id": r["ghat_id"],
                    "zone_name": r["zone_name"],
                    "expected_min": r["expected_min"],
                    "expected_max": r["expected_max"],
                    "battery_pct": r["battery_pct"],
                    "is_simulated": bool(r["is_simulated"]),
                    "last_reading": r["last_reading"],
                    "last_update": r["last_update"],
                    "health": r["health"],
                    "twin_pos": json.loads(r["twin_pos_json"]),
                }
                for r in rows
            ]

    def record_sensor_reading(
        self,
        sensor_id: str,
        gateway_id: str,
        ghat_id: str,
        value: float,
        unit: str,
        battery_pct: float,
        is_simulated: bool,
        health: str,
        sync_state: str,
    ) -> None:
        now = utc_now_iso()
        with self._conn() as conn:
            conn.execute(
                """UPDATE sensors SET last_reading = ?, last_update = ?, battery_pct = ?, is_simulated = ?, health = ?
                   WHERE sensor_id = ?""",
                (value, now, battery_pct, 1 if is_simulated else 0, health, sensor_id),
            )
            conn.execute(
                """INSERT INTO sensor_readings (ts, sensor_id, gateway_id, ghat_id, value, unit, battery_pct, is_simulated, sync_state)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (now, sensor_id, gateway_id, ghat_id, value, unit, battery_pct, 1 if is_simulated else 0, sync_state),
            )

    def update_sensor_health(self, sensor_id: str, health: str) -> None:
        with self._conn() as conn:
            conn.execute("UPDATE sensors SET health = ? WHERE sensor_id = ?", (health, sensor_id))

    def get_sensor_readings(self, sensor_id: Optional[str] = None, limit: int = 100) -> List[Dict[str, Any]]:
        with self._conn() as conn:
            if sensor_id:
                rows = conn.execute(
                    "SELECT * FROM sensor_readings WHERE sensor_id = ? ORDER BY id DESC LIMIT ?",
                    (sensor_id, limit),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM sensor_readings ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in rows]

    # ---- Alerts & Incidents ----
    def has_open_alert(
        self,
        detection_type: str,
        camera_id: Optional[str] = None,
        sensor_id: Optional[str] = None,
        gateway_id: Optional[str] = None,
        ghat_id: Optional[str] = None,
        statuses: tuple[str, ...] = ("ACTIVE", "ACKNOWLEDGED"),
    ) -> bool:
        """Return True if an unresolved alert already exists for the same source and detection type."""
        clauses = ["detection_type = ?"]
        params: List[Any] = [detection_type]
        if camera_id:
            clauses.append("camera_id = ?")
            params.append(camera_id)
        elif sensor_id:
            clauses.append("sensor_id = ?")
            params.append(sensor_id)
        elif gateway_id:
            clauses.append("gateway_id = ?")
            params.append(gateway_id)
        elif ghat_id:
            clauses.append("ghat_id = ?")
            params.append(ghat_id)

        placeholders = ", ".join("?" for _ in statuses)
        clauses.append(f"status IN ({placeholders})")
        params.extend(statuses)

        with self._conn() as conn:
            row = conn.execute(
                f"SELECT 1 FROM alerts WHERE {' AND '.join(clauses)} LIMIT 1",
                params,
            ).fetchone()
            return row is not None

    def insert_alert(self, alert: Dict[str, Any]) -> bool:
        """Insert alert if dedup_key is not already present; returns True if inserted."""
        with self._conn() as conn:
            existing = conn.execute(
                "SELECT alert_id FROM alerts WHERE dedup_key = ?", (alert["dedup_key"],)
            ).fetchone()
            if existing:
                return False
            conn.execute(
                """INSERT INTO alerts
                   (alert_id, timestamp, ts_epoch, ghat_id, ghat_name, camera_id, sensor_id, gateway_id,
                    detection_type, risk_level, affected_region, crowd_count, evidence_json, heatmap_path,
                    snapshot_path, suggested_response_json, connectivity_mode, status, operator_notes,
                    escalated, escalated_to, sync_state, dedup_key)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    alert["alert_id"],
                    alert["timestamp"],
                    alert["ts_epoch"],
                    alert["ghat_id"],
                    alert["ghat_name"],
                    alert.get("camera_id"),
                    alert.get("sensor_id"),
                    alert.get("gateway_id"),
                    alert["detection_type"],
                    alert["risk_level"],
                    alert.get("affected_region", ""),
                    alert.get("crowd_count"),
                    json.dumps(alert.get("evidence", {})),
                    alert.get("heatmap_path", ""),
                    alert.get("snapshot_path", ""),
                    json.dumps(alert.get("suggested_response", [])),
                    alert.get("connectivity_mode", "ONLINE"),
                    alert.get("status", "ACTIVE"),
                    alert.get("operator_notes", ""),
                    1 if alert.get("escalated") else 0,
                    alert.get("escalated_to", ""),
                    alert.get("sync_state", "SYNCED"),
                    alert["dedup_key"],
                ),
            )
            return True

    def _row_to_alert(self, r: sqlite3.Row) -> Dict[str, Any]:
        return {
            "alert_id": r["alert_id"],
            "timestamp": r["timestamp"],
            "ts_epoch": r["ts_epoch"],
            "ghat_id": r["ghat_id"],
            "ghat_name": r["ghat_name"],
            "camera_id": r["camera_id"],
            "sensor_id": r["sensor_id"],
            "gateway_id": r["gateway_id"],
            "detection_type": r["detection_type"],
            "risk_level": r["risk_level"],
            "affected_region": r["affected_region"],
            "crowd_count": r["crowd_count"],
            "evidence": json.loads(r["evidence_json"]),
            "heatmap_path": r["heatmap_path"],
            "snapshot_path": r["snapshot_path"],
            "suggested_response": json.loads(r["suggested_response_json"]),
            "connectivity_mode": r["connectivity_mode"],
            "status": r["status"],
            "operator_notes": r["operator_notes"],
            "escalated": bool(r["escalated"]),
            "escalated_to": r["escalated_to"],
            "sync_state": r["sync_state"],
        }

    def list_alerts(
        self,
        ghat_id: Optional[str] = None,
        camera_id: Optional[str] = None,
        risk_level: Optional[str] = None,
        detection_type: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 200,
    ) -> List[Dict[str, Any]]:
        clauses = []
        params: List[Any] = []
        if ghat_id:
            clauses.append("ghat_id = ?")
            params.append(ghat_id)
        if camera_id:
            clauses.append("camera_id = ?")
            params.append(camera_id)
        if risk_level:
            clauses.append("risk_level = ?")
            params.append(risk_level)
        if detection_type:
            clauses.append("detection_type = ?")
            params.append(detection_type)
        if status:
            clauses.append("status = ?")
            params.append(status)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._conn() as conn:
            rows = conn.execute(
                f"SELECT * FROM alerts {where_sql} ORDER BY ts_epoch DESC LIMIT ?",
                params + [limit],
            ).fetchall()
            return [self._row_to_alert(r) for r in rows]

    def update_alert(self, alert_id: str, status: Optional[str] = None, operator_notes: Optional[str] = None, escalated: Optional[bool] = None, escalated_to: Optional[str] = None) -> Optional[Dict[str, Any]]:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM alerts WHERE alert_id = ?", (alert_id,)).fetchone()
            if not row:
                return None
            new_status = status if status is not None else row["status"]
            new_notes = operator_notes if operator_notes is not None else row["operator_notes"]
            new_esc = (1 if escalated else 0) if escalated is not None else row["escalated"]
            new_esc_to = escalated_to if escalated_to is not None else row["escalated_to"]
            conn.execute(
                """UPDATE alerts SET status = ?, operator_notes = ?, escalated = ?, escalated_to = ?
                   WHERE alert_id = ?""",
                (new_status, new_notes, new_esc, new_esc_to, alert_id),
            )
            updated = conn.execute("SELECT * FROM alerts WHERE alert_id = ?", (alert_id,)).fetchone()
            return self._row_to_alert(updated)

    def insert_incident(self, incident: Dict[str, Any]) -> None:
        with self._conn() as conn:
            conn.execute(
                """INSERT OR REPLACE INTO incidents
                   (incident_id, alert_id, camera_id, ghat_id, timestamp, pre_clip_path, post_clip_path,
                    full_clip_path, heatmap_path, snapshot_path, evidence_json, risk_assessment_json, retention_days)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    incident["incident_id"],
                    incident["alert_id"],
                    incident["camera_id"],
                    incident["ghat_id"],
                    incident["timestamp"],
                    incident.get("pre_clip_path", ""),
                    incident.get("post_clip_path", ""),
                    incident.get("full_clip_path", ""),
                    incident.get("heatmap_path", ""),
                    incident.get("snapshot_path", ""),
                    json.dumps(incident.get("evidence", {})),
                    json.dumps(incident.get("risk_assessment", {})),
                    int(incident.get("retention_days", 14)),
                ),
            )

    def list_incidents(self, ghat_id: Optional[str] = None, camera_id: Optional[str] = None, limit: int = 100) -> List[Dict[str, Any]]:
        clauses = []
        params: List[Any] = []
        if ghat_id:
            clauses.append("ghat_id = ?")
            params.append(ghat_id)
        if camera_id:
            clauses.append("camera_id = ?")
            params.append(camera_id)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._conn() as conn:
            rows = conn.execute(
                f"SELECT * FROM incidents {where_sql} ORDER BY timestamp DESC LIMIT ?",
                params + [limit],
            ).fetchall()
            return [
                {
                    "incident_id": r["incident_id"],
                    "alert_id": r["alert_id"],
                    "camera_id": r["camera_id"],
                    "ghat_id": r["ghat_id"],
                    "timestamp": r["timestamp"],
                    "pre_clip_path": r["pre_clip_path"],
                    "post_clip_path": r["post_clip_path"],
                    "full_clip_path": r["full_clip_path"],
                    "heatmap_path": r["heatmap_path"],
                    "snapshot_path": r["snapshot_path"],
                    "evidence": json.loads(r["evidence_json"]),
                    "risk_assessment": json.loads(r["risk_assessment_json"]),
                    "retention_days": r["retention_days"],
                }
                for r in rows
            ]

    # ---- Telemetry ----
    def insert_telemetry(self, t: Dict[str, Any]) -> None:
        with self._conn() as conn:
            conn.execute(
                """INSERT INTO telemetry_history
                   (ts, ts_epoch, camera_id, ghat_id, people_count, inflow, outflow, net_accumulation,
                    avg_speed, dominant_angle, counterflow_pct, surge_pct, bottleneck_score,
                    queue_length, avg_dwell_sec, risk_score, risk_level, data_quality)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    t["ts"],
                    t["ts_epoch"],
                    t["camera_id"],
                    t["ghat_id"],
                    int(t["people_count"]),
                    int(t.get("inflow", 0)),
                    int(t.get("outflow", 0)),
                    int(t.get("net_accumulation", 0)),
                    float(t.get("avg_speed", 0.0)),
                    float(t.get("dominant_angle", 0.0)),
                    float(t.get("counterflow_pct", 0.0)),
                    float(t.get("surge_pct", 0.0)),
                    float(t.get("bottleneck_score", 0.0)),
                    int(t.get("queue_length", 0)),
                    float(t.get("avg_dwell_sec", 0.0)),
                    float(t.get("risk_score", 0.0)),
                    t.get("risk_level", "NORMAL"),
                    t.get("data_quality", "GOOD"),
                ),
            )

    def query_telemetry(
        self,
        camera_id: Optional[str] = None,
        ghat_id: Optional[str] = None,
        since_epoch: Optional[float] = None,
        until_epoch: Optional[float] = None,
        limit: int = 500,
    ) -> List[Dict[str, Any]]:
        clauses = []
        params: List[Any] = []
        if camera_id:
            clauses.append("camera_id = ?")
            params.append(camera_id)
        if ghat_id:
            clauses.append("ghat_id = ?")
            params.append(ghat_id)
        if since_epoch is not None:
            clauses.append("ts_epoch >= ?")
            params.append(since_epoch)
        if until_epoch is not None:
            clauses.append("ts_epoch <= ?")
            params.append(until_epoch)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._conn() as conn:
            rows = conn.execute(
                f"SELECT * FROM telemetry_history {where_sql} ORDER BY ts_epoch DESC LIMIT ?",
                params + [limit],
            ).fetchall()
            return [dict(r) for r in reversed(rows)]

    # ---- Offline Sync ----
    def count_pending_sync(self) -> Dict[str, int]:
        with self._conn() as conn:
            a = conn.execute("SELECT COUNT(*) FROM alerts WHERE sync_state = 'PENDING_SYNC'").fetchone()[0]
            s = conn.execute("SELECT COUNT(*) FROM sensor_readings WHERE sync_state = 'PENDING_SYNC'").fetchone()[0]
            return {"pending_alerts": a, "pending_readings": s}

    def sync_pending_records(self) -> Dict[str, Any]:
        now = utc_now_iso()
        with self._conn() as conn:
            alerts_rows = conn.execute("SELECT alert_id, dedup_key FROM alerts WHERE sync_state = 'PENDING_SYNC'").fetchall()
            readings_cnt = conn.execute("SELECT COUNT(*) FROM sensor_readings WHERE sync_state = 'PENDING_SYNC'").fetchone()[0]
            conn.execute("UPDATE alerts SET sync_state = 'SYNCED' WHERE sync_state = 'PENDING_SYNC'")
            conn.execute("UPDATE sensor_readings SET sync_state = 'SYNCED' WHERE sync_state = 'PENDING_SYNC'")
            conn.execute(
                """INSERT INTO sync_log (ts, mode, alerts_synced, readings_synced, status, message)
                   VALUES (?, 'ONLINE', ?, ?, 'SUCCESS', ?)""",
                (now, len(alerts_rows), readings_cnt, f"Synchronised {len(alerts_rows)} alerts and {readings_cnt} readings without duplicates."),
            )
        return {"ts": now, "alerts_synced": len(alerts_rows), "readings_synced": readings_cnt}

    def list_sync_logs(self, limit: int = 30) -> List[Dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM sync_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in rows]

    # ---- Audit Log ----
    def add_audit(self, user_role: str, actor: str, action: str, target: str, details: str = "") -> None:
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO audit_log (ts, user_role, actor, action, target, details) VALUES (?, ?, ?, ?, ?, ?)",
                (utc_now_iso(), user_role, actor, action, target, details),
            )

    def list_audit(self, limit: int = 100) -> List[Dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in rows]

    # ---- Backup & Restore ----
    def create_backup(self) -> str:
        backup_dir = DATA_DIR / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        dest = backup_dir / f"rakshak_backup_{stamp}.db"
        with self._lock:
            shutil.copy2(self.db_path, dest)
        return str(dest)

    def list_backups(self) -> List[Dict[str, Any]]:
        backup_dir = DATA_DIR / "backups"
        if not backup_dir.exists():
            return []
        items = []
        for p in sorted(backup_dir.glob("*.db"), reverse=True):
            stat = p.stat()
            items.append({"filename": p.name, "path": str(p), "size_kb": round(stat.st_size / 1024.0, 1), "created": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds")})
        return items

    def restore_backup(self, filename: str) -> bool:
        src = DATA_DIR / "backups" / filename
        if not src.exists():
            return False
        with self._lock:
            shutil.copy2(src, self.db_path)
        return True

    # ---- Control Center Heatmap Dispatches ----
    def insert_heatmap_dispatch(self, d: Dict[str, Any]) -> None:
        with self._conn() as conn:
            conn.execute(
                """INSERT INTO heatmap_dispatches
                   (dispatch_id, timestamp, camera_id, ghat_id, ghat_name, heatmap_mode, window_sec,
                    heatmap_path, people_count, inflow, outflow, occupancy_pct, risk_probability_pct,
                    risk_level, interpretation, sent_by)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    d["dispatch_id"],
                    d["timestamp"],
                    d["camera_id"],
                    d["ghat_id"],
                    d["ghat_name"],
                    d["heatmap_mode"],
                    float(d["window_sec"]),
                    d["heatmap_path"],
                    int(d.get("people_count", 0)),
                    int(d.get("inflow", 0)),
                    int(d.get("outflow", 0)),
                    float(d.get("occupancy_pct", 0.0)),
                    float(d.get("risk_probability_pct", 0.0)),
                    d.get("risk_level", "NORMAL"),
                    d.get("interpretation", ""),
                    d.get("sent_by", "Operator"),
                ),
            )

    def list_heatmap_dispatches(self, limit: int = 30) -> List[Dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM heatmap_dispatches ORDER BY timestamp DESC LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in rows]
