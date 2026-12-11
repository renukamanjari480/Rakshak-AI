"""Analytics aggregation, CSV export, and ReportLab PDF report generation using actual stored data."""

from __future__ import annotations

import csv
import io
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from backend.storage import StorageManager, utc_now_iso


BASE_DIR = Path(__file__).resolve().parent.parent
REPORTS_DIR = BASE_DIR / "outputs" / "reports"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)


class AnalyticsEngine:
    """Computes genuine operational analytics and exports CSV/PDF reports from SQLite."""

    def __init__(self, storage: StorageManager) -> None:
        self.storage = storage

    def get_summary(
        self,
        camera_id: Optional[str] = None,
        ghat_id: Optional[str] = None,
        detection_type: Optional[str] = None,
        since_epoch: Optional[float] = None,
        until_epoch: Optional[float] = None,
    ) -> Dict[str, Any]:
        telemetry = self.storage.query_telemetry(
            camera_id=camera_id,
            ghat_id=ghat_id,
            since_epoch=since_epoch,
            until_epoch=until_epoch,
            limit=800,
        )
        alerts = self.storage.list_alerts(
            ghat_id=ghat_id,
            camera_id=camera_id,
            detection_type=detection_type,
            limit=500,
        )
        if since_epoch is not None:
            alerts = [a for a in alerts if a["ts_epoch"] >= since_epoch]
        if until_epoch is not None:
            alerts = [a for a in alerts if a["ts_epoch"] <= until_epoch]

        cameras = self.storage.list_cameras()
        sensors = self.storage.list_sensors()
        gateways = self.storage.list_gateways()

        # Per camera & per ghat latest/peak/avg from actual telemetry
        cam_stats: Dict[str, Dict[str, Any]] = {}
        ghat_stats: Dict[str, Dict[str, Any]] = {}
        direction_buckets = {"N (315-45°)": 0, "E (45-135°)": 0, "S (135-225°)": 0, "W (225-315°)": 0}

        for row in telemetry:
            cid = row["camera_id"]
            gid = row["ghat_id"]
            cs = cam_stats.setdefault(cid, {"camera_id": cid, "samples": 0, "peak_count": 0, "sum_count": 0, "sum_speed": 0.0, "latest_count": 0})
            cs["samples"] += 1
            cs["peak_count"] = max(cs["peak_count"], row["people_count"])
            cs["sum_count"] += row["people_count"]
            cs["sum_speed"] += row["avg_speed"]
            cs["latest_count"] = row["people_count"]

            gs = ghat_stats.setdefault(gid, {"ghat_id": gid, "samples": 0, "peak_count": 0, "sum_count": 0, "inflow": 0, "outflow": 0})
            gs["samples"] += 1
            gs["peak_count"] = max(gs["peak_count"], row["people_count"])
            gs["sum_count"] += row["people_count"]
            gs["inflow"] = max(gs["inflow"], row["inflow"])
            gs["outflow"] = max(gs["outflow"], row["outflow"])

            ang = float(row.get("dominant_angle", 0.0)) % 360.0
            if row["people_count"] > 0:
                if ang < 45 or ang >= 315:
                    direction_buckets["E (45-135°)" if False else "N (315-45°)"] += 1
                elif ang < 135:
                    direction_buckets["E (45-135°)"] += 1
                elif ang < 225:
                    direction_buckets["S (135-225°)"] += 1
                else:
                    direction_buckets["W (225-315°)"] += 1

        for cs in cam_stats.values():
            cs["avg_count"] = round(cs["sum_count"] / max(cs["samples"], 1), 1)
            cs["avg_speed"] = round(cs["sum_speed"] / max(cs["samples"], 1), 1)
        for gs in ghat_stats.values():
            gs["avg_count"] = round(gs["sum_count"] / max(gs["samples"], 1), 1)

        alert_counts: Dict[str, int] = {}
        for a in alerts:
            dt = a["detection_type"]
            alert_counts[dt] = alert_counts.get(dt, 0) + 1

        active_cams = sum(1 for c in cameras if c["status"] in ("PROCESSING", "PAUSED"))
        healthy_sensors = sum(1 for s in sensors if s["health"] != "NOT_RESPONDING")
        online_gws = sum(1 for g in gateways if g["status"] == "ONLINE")

        return {
            "telemetry_points": telemetry[-180:],
            "camera_stats": list(cam_stats.values()),
            "ghat_stats": list(ghat_stats.values()),
            "direction_distribution": direction_buckets,
            "alert_frequency": alert_counts,
            "total_alerts": len(alerts),
            "counterflow_events": alert_counts.get("COUNTER_FLOW", 0),
            "surge_events": alert_counts.get("SUDDEN_SURGE", 0),
            "bottleneck_events": alert_counts.get("BOTTLENECK", 0),
            "camera_uptime_pct": round((active_cams / max(len(cameras), 1)) * 100.0, 1),
            "sensor_availability_pct": round((healthy_sensors / max(len(sensors), 1)) * 100.0, 1),
            "gateway_availability_pct": round((online_gws / max(len(gateways), 1)) * 100.0, 1),
            "has_data": len(telemetry) > 0 or len(alerts) > 0,
        }

    def export_csv(
        self,
        camera_id: Optional[str] = None,
        ghat_id: Optional[str] = None,
    ) -> str:
        rows = self.storage.query_telemetry(camera_id=camera_id, ghat_id=ghat_id, limit=2000)
        buf = io.StringIO()
        fieldnames = [
            "ts", "camera_id", "ghat_id", "people_count", "inflow", "outflow",
            "net_accumulation", "avg_speed", "dominant_angle", "counterflow_pct",
            "surge_pct", "bottleneck_score", "queue_length", "avg_dwell_sec",
            "risk_score", "risk_level", "data_quality",
        ]
        writer = csv.DictWriter(buf, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for r in rows:
            writer.writerow(r)
        return buf.getvalue()

    def export_pdf(
        self,
        camera_id: Optional[str] = None,
        ghat_id: Optional[str] = None,
    ) -> Path:
        summary = self.get_summary(camera_id=camera_id, ghat_id=ghat_id)
        alerts = self.storage.list_alerts(ghat_id=ghat_id, camera_id=camera_id, limit=40)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = REPORTS_DIR / f"rakshak_report_{stamp}.pdf"

        doc = SimpleDocTemplate(str(out_path), pagesize=A4)
        styles = getSampleStyleSheet()
        elements: List[Any] = []

        elements.append(Paragraph("RAKSHAK AI — GODAVARI PUSHKARALU 2027", styles["Title"]))
        elements.append(Paragraph("Intelligent Crowd Safety & Early Warning Operational Report", styles["Heading2"]))
        elements.append(Paragraph(f"Generated (UTC): {utc_now_iso()} | Filter Ghat: {ghat_id or 'ALL'} | Filter Camera: {camera_id or 'ALL'}", styles["Normal"]))
        elements.append(Spacer(1, 12))

        kpi_data = [
            ["Metric", "Value"],
            ["Total Recorded Alerts (filtered)", str(summary["total_alerts"])],
            ["Counter-Flow Events", str(summary["counterflow_events"])],
            ["Sudden Surge Events", str(summary["surge_events"])],
            ["Bottleneck Events", str(summary["bottleneck_events"])],
            ["Sensor Availability", f"{summary['sensor_availability_pct']}%"],
            ["LoRa Gateway Availability", f"{summary['gateway_availability_pct']}%"],
        ]
        t = Table(kpi_data, colWidths=[260, 180])
        t.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0B2545")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.whitesmoke, colors.HexColor("#EEF4FA")]),
                ]
            )
        )
        elements.append(t)
        elements.append(Spacer(1, 14))

        elements.append(Paragraph("Per-Camera Processed Telemetry Summary", styles["Heading3"]))
        cam_rows = [["Camera ID", "Samples", "Peak Count", "Avg Count", "Avg Speed (px/s)"]]
        for cs in summary["camera_stats"]:
            cam_rows.append([cs["camera_id"], str(cs["samples"]), str(cs["peak_count"]), str(cs["avg_count"]), str(cs["avg_speed"])])
        if len(cam_rows) == 1:
            cam_rows.append(["No processed video telemetry recorded yet", "-", "-", "-", "-"])
        ct = Table(cam_rows, colWidths=[110, 70, 80, 80, 100])
        ct.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#133B5C")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ]
            )
        )
        elements.append(ct)
        elements.append(Spacer(1, 14))

        elements.append(Paragraph("Recent Alerts", styles["Heading3"]))
        al_rows = [["Alert ID", "Timestamp", "Type", "Risk", "Ghat / Camera", "Status"]]
        for a in alerts[:20]:
            al_rows.append([a["alert_id"], a["timestamp"][:19], a["detection_type"], a["risk_level"], f"{a['ghat_name']} ({a.get('camera_id') or a.get('sensor_id') or '-'})", a["status"]])
        if len(al_rows) == 1:
            al_rows.append(["No alerts recorded", "-", "-", "-", "-", "-"])
        at = Table(al_rows, colWidths=[75, 95, 85, 55, 115, 65])
        at.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#133B5C")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ]
            )
        )
        elements.append(at)
        doc.build(elements)
        return out_path
