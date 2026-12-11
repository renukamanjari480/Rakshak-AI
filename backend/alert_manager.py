"""Central alert lifecycle, suggested responses, escalation, and diversion advisories."""

from __future__ import annotations

import time
import uuid
from typing import Any, Dict, List, Optional

from backend.storage import StorageManager, utc_now_iso


SUGGESTED_RESPONSES: Dict[str, List[str]] = {
    "COUNTER_FLOW": [
        "Verify affected footage on Live Monitoring.",
        "Inspect opposing pedestrian movement in the flagged corridor.",
        "Coordinate separate one-way movement routes with field stewards (human approval required).",
    ],
    "SUDDEN_SURGE": [
        "Verify the affected video feed for crowd acceleration.",
        "Inform field personnel stationed at the ghat sector.",
        "Coordinate controlled entry / holding gates where appropriate.",
    ],
    "BOTTLENECK": [
        "Inspect the restricted passage and check inflow vs outflow balance.",
        "Evaluate nearby alternative pathways in Safe Route Support.",
        "Coordinate crowd diversion or controlled entry after supervisor confirmation.",
    ],
    "CROWD_ACCUMULATION": [
        "Review occupancy percentage against operational threshold.",
        "Prepare staggered entry at upstream gates.",
        "Monitor inflow/outflow trend over the next 5-minute window.",
    ],
    "BEHAVIOUR_INDICATOR": [
        "Visually verify the flagged behaviour indicator (running / ground posture / dispersal).",
        "Confirm whether medical or steward assistance is needed.",
        "Do not act solely on automated score without visual confirmation.",
    ],
    "CAMERA_FAILURE": [
        "Inspect the affected camera status and view the last successful frame.",
        "Check power, PoE switch, or RTSP/video stream link.",
        "Request maintenance inspection for the camera unit.",
    ],
    "LOW_VISIBILITY": [
        "Verify lens condition, lighting, or fog/glare on the camera feed.",
        "Note reduced detection confidence; do not treat poor visibility as a crowd emergency.",
        "Dispatch technical check if obstruction persists.",
    ],
    "SENSOR_FAILURE": [
        "Identify the sensor ID and review its last received reading and timestamp.",
        "Request physical inspection of the sensor node.",
        "Check sensor power/battery, wiring, and LoRa gateway connectivity.",
    ],
    "LORA_GATEWAY_FAILURE": [
        "Check LoRa gateway power, antenna connection, and serial/USB link.",
        "Verify whether mapped sensors can relay through an adjacent gateway.",
        "Dispatch field technician if heartbeat does not resume.",
    ],
    "NETWORK_FAILURE": [
        "System continues local AI processing and local SQLite buffering in Offline Mode.",
        "Check control-room uplink router or cellular backhaul.",
        "Pending records will synchronise automatically once connectivity returns.",
    ],
}


PERSISTENT_FAULT_TYPES = {
    "SENSOR_FAILURE",
    "LORA_GATEWAY_FAILURE",
    "CAMERA_FAILURE",
    "NETWORK_FAILURE",
}


class AlertManager:
    """Manages alert creation, cooldown deduplication, workflow transitions, and escalation."""

    def __init__(self, storage: StorageManager, cooldown_sec: float = 25.0) -> None:
        self.storage = storage
        self.cooldown_sec = cooldown_sec
        self._last_fired: Dict[str, float] = {}

    def create_alert(
        self,
        ghat_id: str,
        ghat_name: str,
        detection_type: str,
        risk_level: str,
        affected_region: str,
        evidence: Dict[str, Any],
        camera_id: Optional[str] = None,
        sensor_id: Optional[str] = None,
        gateway_id: Optional[str] = None,
        crowd_count: Optional[int] = None,
        heatmap_path: str = "",
        snapshot_path: str = "",
        custom_dedup: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        now_epoch = time.time()
        source_key = camera_id or sensor_id or gateway_id or ghat_id
        cooldown_key = f"{source_key}:{detection_type}"
        if now_epoch - self._last_fired.get(cooldown_key, 0.0) < self.cooldown_sec:
            return None

        # Prevent continuous alert flooding while an alert for the same source/type is already open
        open_statuses = ("ACTIVE", "ACKNOWLEDGED") if detection_type in PERSISTENT_FAULT_TYPES else ("ACTIVE",)
        if self.storage.has_open_alert(
            detection_type=detection_type,
            camera_id=camera_id,
            sensor_id=sensor_id,
            gateway_id=gateway_id,
            ghat_id=ghat_id,
            statuses=open_statuses,
        ):
            self._last_fired[cooldown_key] = now_epoch
            return None

        self._last_fired[cooldown_key] = now_epoch
        sys_cfg = self.storage.get_setting("system")
        is_offline = bool(sys_cfg.get("offline_mode", False))
        conn_mode = "OFFLINE" if is_offline else "ONLINE"
        sync_state = "PENDING_SYNC" if is_offline else "SYNCED"

        bucket = int(now_epoch // max(self.cooldown_sec, 1.0))
        dedup_key = custom_dedup or f"{cooldown_key}:{bucket}"
        alert_id = f"ALT-{time.strftime('%H%M%S')}-{uuid.uuid4().hex[:5].upper()}"

        alert = {
            "alert_id": alert_id,
            "timestamp": utc_now_iso(),
            "ts_epoch": now_epoch,
            "ghat_id": ghat_id,
            "ghat_name": ghat_name,
            "camera_id": camera_id,
            "sensor_id": sensor_id,
            "gateway_id": gateway_id,
            "detection_type": detection_type,
            "risk_level": risk_level,
            "affected_region": affected_region,
            "crowd_count": crowd_count,
            "evidence": evidence,
            "heatmap_path": heatmap_path,
            "snapshot_path": snapshot_path,
            "suggested_response": SUGGESTED_RESPONSES.get(detection_type, ["Verify condition and notify duty supervisor."]),
            "connectivity_mode": conn_mode,
            "status": "ACTIVE",
            "operator_notes": "",
            "escalated": False,
            "escalated_to": "",
            "sync_state": sync_state,
            "dedup_key": dedup_key,
        }
        inserted = self.storage.insert_alert(alert)
        return alert if inserted else None

    def transition_alert(
        self,
        alert_id: str,
        status: Optional[str] = None,
        operator_notes: Optional[str] = None,
        role: str = "Operator",
        actor: str = "control-room",
    ) -> Optional[Dict[str, Any]]:
        updated = self.storage.update_alert(alert_id, status=status, operator_notes=operator_notes)
        if updated:
            self.storage.add_audit(
                user_role=role,
                actor=actor,
                action=f"ALERT_{status or 'NOTE_UPDATE'}",
                target=alert_id,
                details=operator_notes or "",
            )
        return updated

    def check_escalations(self) -> List[Dict[str, Any]]:
        sys_cfg = self.storage.get_setting("system")
        timeout_sec = float(sys_cfg.get("escalation_timeout_sec", 45.0))
        supervisor = sys_cfg.get("supervisor_contact", "Control Room Duty Supervisor")
        now = time.time()
        escalated_list: List[Dict[str, Any]] = []

        active_critical = self.storage.list_alerts(risk_level="CRITICAL", status="ACTIVE", limit=50)
        for alert in active_critical:
            if not alert["escalated"] and (now - float(alert["ts_epoch"])) >= timeout_sec:
                upd = self.storage.update_alert(
                    alert["alert_id"],
                    escalated=True,
                    escalated_to=supervisor,
                )
                if upd:
                    self.storage.add_audit(
                        user_role="System",
                        actor="escalation-monitor",
                        action="AUTO_ESCALATE_CRITICAL",
                        target=alert["alert_id"],
                        details=f"Unacknowledged for >={timeout_sec:.0f}s; escalated to {supervisor}",
                    )
                    escalated_list.append(upd)
        return escalated_list


def compute_diversion_advisories(
    ghats: List[Dict[str, Any]],
    pathways: List[Dict[str, Any]],
    zone_metrics: Dict[str, Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Identify congested pathways/zones and suggest lower-congestion alternative routes (advisory only)."""
    pw_map = {p["id"]: p for p in pathways}
    zone_names: Dict[str, str] = {}
    for g in ghats:
        for z in g.get("zones", []):
            zone_names[z["zone_id"]] = f"{g['name']} — {z['name']}"

    advisories: List[Dict[str, Any]] = []
    for p in pathways:
        m_from = zone_metrics.get(p["from_zone"], {})
        m_to = zone_metrics.get(p["to_zone"], {})
        risk = "CRITICAL" if ("CRITICAL" in (m_from.get("risk_level"), m_to.get("risk_level"))) else (
            "WARNING" if ("WARNING" in (m_from.get("risk_level"), m_to.get("risk_level"))) else "NORMAL"
        )
        if risk in ("WARNING", "CRITICAL"):
            alts = []
            for alt_id in p.get("alt_routes", []):
                alt_pw = pw_map.get(alt_id)
                if alt_pw:
                    alt_from = zone_metrics.get(alt_pw["from_zone"], {})
                    alt_to = zone_metrics.get(alt_pw["to_zone"], {})
                    alt_load = max(float(alt_from.get("occupancy_pct", 0.0)), float(alt_to.get("occupancy_pct", 0.0)))
                    alts.append(
                        {
                            "pathway_id": alt_pw["id"],
                            "name": alt_pw["name"],
                            "estimated_occupancy_pct": round(alt_load, 1),
                            "is_narrow": alt_pw["is_narrow"],
                        }
                    )
            alts.sort(key=lambda x: x["estimated_occupancy_pct"])
            advisories.append(
                {
                    "pathway_id": p["id"],
                    "pathway_name": p["name"],
                    "from_zone": zone_names.get(p["from_zone"], p["from_zone"]),
                    "to_zone": zone_names.get(p["to_zone"], p["to_zone"]),
                    "risk_level": risk,
                    "is_narrow": p["is_narrow"],
                    "recommended_alternatives": alts,
                    "advisory_text": (
                        f"Consider advising stewards to redirect pedestrian flow from {p['name']} "
                        + (f"toward {alts[0]['name']} ({alts[0]['estimated_occupancy_pct']}% load)." if alts else "by slowing upstream gate entry.")
                        + " Human supervisor approval required."
                    ),
                }
            )
    return advisories
