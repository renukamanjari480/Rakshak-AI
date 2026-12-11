"""Online/Offline operating mode manager and duplicate-free synchronisation."""

from __future__ import annotations

import socket
from typing import Any, Dict

from backend.alert_manager import AlertManager
from backend.storage import StorageManager


class OfflineManager:
    """Handles Online/Offline transitions, local buffering status, and deduplicated sync."""

    def __init__(self, storage: StorageManager, alert_manager: AlertManager) -> None:
        self.storage = storage
        self.alert_manager = alert_manager
        self._last_sync_ts: str = ""

    def check_internet_available(self, timeout_sec: float = 1.2) -> bool:
        try:
            sock = socket.create_connection(("1.1.1.1", 53), timeout=timeout_sec)
            sock.close()
            return True
        except Exception:
            return False

    def get_status(self) -> Dict[str, Any]:
        sys_cfg = self.storage.get_setting("system")
        offline_mode = bool(sys_cfg.get("offline_mode", False))
        pending = self.storage.count_pending_sync()
        logs = self.storage.list_sync_logs(limit=15)
        last_sync = logs[0]["ts"] if logs else (self._last_sync_ts or "Never")
        return {
            "mode": "OFFLINE" if offline_mode else "ONLINE",
            "offline_mode": offline_mode,
            "internet_reachable": False if offline_mode else self.check_internet_available(),
            "last_sync_time": last_sync,
            "pending_alerts": pending["pending_alerts"],
            "pending_readings": pending["pending_readings"],
            "sync_history": logs,
        }

    def set_mode(self, offline: bool, actor: str = "operator", role: str = "Supervisor") -> Dict[str, Any]:
        self.storage.update_setting("system", {"offline_mode": bool(offline)})
        self.storage.add_audit(
            user_role=role,
            actor=actor,
            action="SET_OPERATING_MODE",
            target="system",
            details=f"Switched to {'OFFLINE' if offline else 'ONLINE'} mode",
        )
        if offline:
            ghats = self.storage.list_ghats()
            g0 = ghats[0] if ghats else {"ghat_id": "system", "name": "Control Room"}
            self.alert_manager.create_alert(
                ghat_id=g0["ghat_id"],
                ghat_name=g0["name"],
                detection_type="NETWORK_FAILURE",
                risk_level="WARNING",
                affected_region="Central Uplink",
                evidence={"reason": "Operating in local Offline Mode; AI processing and SQLite persistence remain active."},
            )
            return self.get_status()
        else:
            return self.sync_now(actor=actor, role=role)

    def sync_now(self, actor: str = "operator", role: str = "Supervisor") -> Dict[str, Any]:
        sys_cfg = self.storage.get_setting("system")
        if bool(sys_cfg.get("offline_mode", False)):
            return {"synced": False, "message": "Cannot synchronise while Offline Mode is active.", **self.get_status()}
        res = self.storage.sync_pending_records()
        self._last_sync_ts = res["ts"]
        self.storage.add_audit(
            user_role=role,
            actor=actor,
            action="SYNC_PENDING_RECORDS",
            target="central_server",
            details=f"Alerts: {res['alerts_synced']}, Readings: {res['readings_synced']}",
        )
        return {"synced": True, "sync_result": res, **self.get_status()}
