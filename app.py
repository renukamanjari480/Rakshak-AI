"""RAKSHAK AI — Godavari Pushkaralu 2027 FastAPI Application & Pipeline Orchestrator."""

from __future__ import annotations

import mimetypes
import shutil
import time
from contextlib import asynccontextmanager
from pathlib import Path

mimetypes.add_type("text/css", ".css")
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("image/svg+xml", ".svg")
from typing import Any, Dict, List, Optional

import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.alert_manager import AlertManager, compute_diversion_advisories
from backend.analytics import AnalyticsEngine
from backend.camera_manager import CameraManager
from backend.detection import PersonDetector
from backend.incident_replay import IncidentRecorder
from backend.lora_gateway import LoRaGatewayManager
from backend.offline_manager import OfflineManager
from backend.sensor_manager import SensorManager
from backend.storage import StorageManager, utc_now_iso


BASE_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = BASE_DIR / "frontend"
VIDEOS_DIR = BASE_DIR / "videos"
OUTPUTS_DIR = BASE_DIR / "outputs"
MODELS_DIR = BASE_DIR / "models"

for d in (FRONTEND_DIR, VIDEOS_DIR, OUTPUTS_DIR, MODELS_DIR):
    d.mkdir(parents=True, exist_ok=True)


storage = StorageManager()
alert_manager = AlertManager(storage)
incident_recorder = IncidentRecorder(storage)
sys_cfg_init = storage.get_setting("system")
thresh_init = storage.get_setting("thresholds")

detector = PersonDetector(
    model_path=BASE_DIR / sys_cfg_init.get("model_path", "models/yolo11n.pt"),
    conf_default=float(thresh_init.get("detection_confidence", 0.35)),
    iou_default=float(thresh_init.get("iou_threshold", 0.45)),
)
camera_manager = CameraManager(storage, detector, alert_manager, incident_recorder)
lora_manager = LoRaGatewayManager(storage, alert_manager)
sensor_manager = SensorManager(storage, alert_manager)
offline_manager = OfflineManager(storage, alert_manager)
analytics_engine = AnalyticsEngine(storage)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    lora_manager.start()
    sensor_manager.start()
    try:
        yield
    finally:
        camera_manager.stop_all()
        sensor_manager.stop()
        lora_manager.stop()


app = FastAPI(
    title="RAKSHAK AI — Godavari Pushkaralu 2027",
    description="Intelligent Crowd Safety, Monitoring and Early Warning System",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")
app.mount("/styles", StaticFiles(directory=str(FRONTEND_DIR / "styles")), name="styles")
app.mount("/components", StaticFiles(directory=str(FRONTEND_DIR / "components")), name="components")
app.mount("/pages", StaticFiles(directory=str(FRONTEND_DIR / "pages")), name="pages")
app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIR / "assets")), name="assets")
app.mount("/outputs", StaticFiles(directory=str(OUTPUTS_DIR)), name="outputs")
app.mount("/videos", StaticFiles(directory=str(VIDEOS_DIR)), name="videos")


@app.get("/app.js")
def serve_app_js() -> FileResponse:
    return FileResponse(path=str(FRONTEND_DIR / "app.js"), media_type="text/javascript")


# ---- Pydantic Schemas ----
class CameraUpsert(BaseModel):
    camera_id: str
    name: str
    ghat_id: str
    zone_id: str = ""
    zone_name: str = ""
    location_desc: str = ""
    source_type: str = "unassigned"
    source_uri: str = ""
    enabled: bool = True
    conf_threshold: float = 0.35
    roi_polygon: List[List[float]] = [[0.15, 0.22], [0.85, 0.22], [0.85, 0.85], [0.15, 0.85]]
    counting_line: Dict[str, Any] = {"p1": [0.15, 0.52], "p2": [0.85, 0.52], "in_direction": [0, 1]}
    twin_pos: List[float] = [200, 180]


class CameraControl(BaseModel):
    action: str  # start | pause | resume | stop
    source_type: Optional[str] = None
    source_uri: Optional[str] = None
    loop_video: bool = True
    risk_window_sec: Optional[float] = None


class BatchCameraItem(BaseModel):
    camera_id: str
    source_type: Optional[str] = None
    source_uri: Optional[str] = None
    loop_video: bool = True


class BatchCameraControl(BaseModel):
    action: str  # start_all | stop_all
    cameras: List[BatchCameraItem] = []


class AlertAction(BaseModel):
    status: Optional[str] = None  # ACTIVE | ACKNOWLEDGED | UNDER_REVIEW | RESOLVED
    operator_notes: Optional[str] = None
    role: str = "Supervisor"
    actor: str = "control-room"


class ModeSwitch(BaseModel):
    offline: bool
    role: str = "Supervisor"
    actor: str = "control-room"


class GatewayUpsert(BaseModel):
    gateway_id: str
    name: str
    ghat_id: str
    mode: str = "simulated"
    serial_port: str = ""
    baud_rate: int = 115200
    frequency_mhz: float = 865.4


class LoRaSimAction(BaseModel):
    action: str  # pause_sensor | resume_sensor | disconnect_gateway | reconnect_gateway | inject_reading
    target_id: str
    value: Optional[float] = None


class PoliceTransferRequest(BaseModel):
    reason: str = ""
    role: str = "Supervisor"
    actor: str = "control-room"


class HeatmapDispatchRequest(BaseModel):
    mode: str = "density"
    window_sec: float = 60.0
    role: str = "Operator"
    actor: str = "control-room"


class SettingsUpdate(BaseModel):
    system: Optional[Dict[str, Any]] = None
    thresholds: Optional[Dict[str, Any]] = None
    ghat_threshold: Optional[Dict[str, Any]] = None
    role: str = "Administrator"
    actor: str = "control-room"


# ---- Root UI ----
@app.get("/", response_class=HTMLResponse)
def serve_index() -> HTMLResponse:
    index_path = FRONTEND_DIR / "index.html"
    if not index_path.exists():
        return HTMLResponse("<h1>RAKSHAK AI UI not found</h1>", status_code=404)
    return HTMLResponse(index_path.read_text(encoding="utf-8"))


# ---- Helper aggregation ----
def _build_dashboard_data() -> Dict[str, Any]:
    ghats = storage.list_ghats()
    cameras = storage.list_cameras()
    pathways = storage.list_pathways()
    states = camera_manager.get_all_states()
    alerts = storage.list_alerts(limit=300)
    gateways = storage.list_gateways()
    sensors = storage.list_sensors()
    offline_info = offline_manager.get_status()
    sys_cfg = storage.get_setting("system")

    active_alerts = [a for a in alerts if a["status"] in ("ACTIVE", "ACKNOWLEDGED", "UNDER_REVIEW")]

    total_people = 0
    active_cam_cnt = 0
    offline_cam_cnt = 0

    for cam in cameras:
        cid = cam["camera_id"]
        st = states.get(cid, {})
        proc_status = st.get("processing_status", cam.get("status", "IDLE"))
        if proc_status in ("PROCESSING", "PAUSED"):
            active_cam_cnt += 1
        elif proc_status in ("DISCONNECTED", "FROZEN", "BLOCKED") or not cam["enabled"]:
            offline_cam_cnt += 1
        if proc_status == "PROCESSING":
            total_people += int(st.get("people", {}).get("current_count", 0))

    zone_metrics: Dict[str, Dict[str, Any]] = {}
    ghat_summaries: List[Dict[str, Any]] = []
    normal_zones = 0
    warning_zones = 0
    critical_zones = 0

    for g in ghats:
        gid = g["ghat_id"]
        g_cams = [c for c in cameras if c["ghat_id"] == gid]
        g_people = 0
        g_inflow = 0
        g_outflow = 0
        g_risk = "NORMAL"
        g_risk_prob = 2.0
        g_online_cams = 0
        g_last_ts = ""

        for c in g_cams:
            if c.get("last_frame_ts") and c["last_frame_ts"] > g_last_ts:
                g_last_ts = c["last_frame_ts"]
            st = states.get(c["camera_id"], {})
            if st.get("processing_status") == "PROCESSING":
                g_online_cams += 1
                ppl = st.get("people", {})
                cnt = int(ppl.get("current_count", 0))
                g_people += cnt
                g_inflow += int(ppl.get("inflow", 0))
                g_outflow += int(ppl.get("outflow", 0))
                rk = st.get("risk", {})
                r_lvl = rk.get("risk_level", "NORMAL")
                g_risk_prob = max(g_risk_prob, float(rk.get("risk_probability_pct", 2.0)))
                if r_lvl == "CRITICAL":
                    g_risk = "CRITICAL"
                elif r_lvl == "WARNING" and g_risk != "CRITICAL":
                    g_risk = "WARNING"

        # Per-zone occupancy & risk
        for z in g.get("zones", []):
            zid = z["zone_id"]
            z_cams = [c for c in g_cams if c.get("zone_id") == zid]
            z_people = sum(
                int(states.get(c["camera_id"], {}).get("people", {}).get("current_count", 0))
                for c in z_cams
                if states.get(c["camera_id"], {}).get("processing_status") == "PROCESSING"
            )
            z_risk = "NORMAL"
            for c in z_cams:
                st = states.get(c["camera_id"], {})
                if st.get("processing_status") == "PROCESSING":
                    rl = st.get("risk", {}).get("risk_level", "NORMAL")
                    if rl == "CRITICAL":
                        z_risk = "CRITICAL"
                    elif rl == "WARNING" and z_risk != "CRITICAL":
                        z_risk = "WARNING"

            if z_risk == "CRITICAL":
                critical_zones += 1
            elif z_risk == "WARNING":
                warning_zones += 1
            else:
                normal_zones += 1

            zone_metrics[zid] = {
                "zone_id": zid,
                "name": z["name"],
                "type": z["type"],
                "people_count": z_people,
                "capacity": z["capacity"],
                "occupancy_pct": round((z_people / max(z["capacity"], 1)) * 100.0, 1),
                "risk_level": z_risk,
            }

        occ_pct = round((g_people / max(g["estimated_capacity"], 1)) * 100.0, 1)
        if occ_pct >= 85.0 or g_people >= int(g["operational_threshold"]):
            g_risk = "CRITICAL"
            g_risk_prob = max(g_risk_prob, 86.0)
        elif occ_pct >= 65.0:
            if g_risk == "NORMAL":
                g_risk = "WARNING"
            g_risk_prob = max(g_risk_prob, 58.0)

        g_risk_prob = round(min(g_risk_prob, 99.0), 1)
        stop_entry = g_risk == "CRITICAL" or occ_pct >= 85.0 or g_people >= int(g["operational_threshold"])
        prior_police_notice = stop_entry or g_risk == "WARNING" or occ_pct >= 65.0 or g_risk_prob >= 50.0
        siren_recommended = stop_entry or g_risk_prob >= 75.0

        if stop_entry:
            advice_headline = "STOP INCOMING PEOPLE — HIGH OCCUPANCY / EXTREME CONDITION"
            what_to_do = [
                f"Stop incoming pilgrim entry at upstream gates for {g['name']} ({g_people}/{g['estimated_capacity']}, {occ_pct}%).",
                "Hold incoming groups in upstream staging lanes and open relief exit corridors.",
                "Sound control-room siren and transfer crowd-management dispatch to Police Sector Desk (operator confirmation).",
            ]
        elif prior_police_notice:
            advice_headline = "PRIOR NOTIFICATION — RISING CROWD PRESSURE"
            what_to_do = [
                f"Notify Police Crowd Management desk ahead of saturation ({occ_pct}% occupancy, {g_risk_prob}% risk probability).",
                "Slow down inflow rate at entry gates and keep exit walkways clear.",
            ]
        else:
            advice_headline = "NORMAL FLOW — STANDARD MONITORING"
            what_to_do = [
                "Continue monitoring entering/leaving counts and movement direction.",
            ]

        g_alerts = [a for a in active_alerts if a["ghat_id"] == gid]
        latest_alert = g_alerts[0] if g_alerts else None
        conn_status = f"{g_online_cams}/{len(g_cams)} Active" if g_cams else "No Cameras"

        ghat_summaries.append(
            {
                "ghat_id": gid,
                "name": g["name"],
                "name_te": g.get("name_te", g["name"]),
                "is_demo_profile": g["is_demo_profile"],
                "camera_count": len(g_cams),
                "active_cameras": g_online_cams,
                "crowd_count": g_people,
                "inflow": g_inflow,
                "outflow": g_outflow,
                "net_accumulation": g_inflow - g_outflow,
                "estimated_capacity": g["estimated_capacity"],
                "operational_threshold": g["operational_threshold"],
                "occupancy_pct": occ_pct,
                "risk_level": g_risk,
                "risk_probability_pct": g_risk_prob,
                "stop_entry_recommended": stop_entry,
                "prior_police_notice": prior_police_notice,
                "siren_recommended": siren_recommended,
                "advice_headline": advice_headline,
                "what_to_do": what_to_do,
                "last_updated": g_last_ts or utc_now_iso(),
                "connectivity_status": conn_status,
                "latest_alert": latest_alert,
                "zones": [zone_metrics[z["zone_id"]] for z in g.get("zones", [])],
            }
        )

    diversion_advisories = compute_diversion_advisories(ghats, pathways, zone_metrics)
    camera_comparison = _build_camera_comparison(ghats, cameras, states)

    return {
        "demo_disclaimer": sys_cfg.get("demo_disclaimer", ""),
        "kpis": {
            "total_ghats": len(ghats),
            "total_cameras": len(cameras),
            "active_cameras": active_cam_cnt,
            "offline_cameras": offline_cam_cnt,
            "total_people_detected": total_people,
            "normal_zones": normal_zones,
            "warning_zones": warning_zones,
            "critical_zones": critical_zones,
            "active_alerts": len(active_alerts),
            "critical_alerts": sum(1 for a in active_alerts if a["risk_level"] == "CRITICAL"),
            "connected_gateways": sum(1 for g in gateways if g["status"] == "ONLINE"),
            "total_gateways": len(gateways),
            "connected_sensors": sum(1 for s in sensors if s["health"] != "NOT_RESPONDING"),
            "total_sensors": len(sensors),
            "operating_mode": offline_info["mode"],
            "last_sync_time": offline_info["last_sync_time"],
            "server_timestamp": utc_now_iso(),
            "siren_active": any(gs["siren_recommended"] for gs in ghat_summaries) or any(a["risk_level"] == "CRITICAL" for a in active_alerts),
            "prior_police_notice": any(gs["prior_police_notice"] for gs in ghat_summaries),
            "max_risk_probability_pct": round(max([gs["risk_probability_pct"] for gs in ghat_summaries] + [2.0]), 1),
            "detector_ready": detector.is_loaded,
            "detector_device": detector.device,
            "detector_error": detector.load_error or "",
        },
        "ghats": ghat_summaries,
        "pathways": pathways,
        "zone_metrics": zone_metrics,
        "diversion_advisories": diversion_advisories,
        "camera_comparison": camera_comparison,
        "dispatched_heatmaps": storage.list_heatmap_dispatches(limit=12),
        "recent_alerts": alerts[:15],
    }


def _build_camera_comparison(
    ghats: Optional[List[Dict[str, Any]]] = None,
    cameras: Optional[List[Dict[str, Any]]] = None,
    states: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    ghat_map = {g["ghat_id"]: g["name"] for g in (ghats if ghats is not None else storage.list_ghats())}
    cam_list = cameras if cameras is not None else storage.list_cameras()
    state_map = states if states is not None else camera_manager.get_all_states()

    rows: List[Dict[str, Any]] = []
    for c in cam_list:
        cid = c["camera_id"]
        st = state_map.get(cid, {})
        proc_status = st.get("processing_status", c.get("status", "IDLE"))
        ppl = st.get("people", {})
        mov = st.get("movement", {})
        cf = st.get("counterflow", {})
        sg = st.get("surge", {})
        bn = st.get("bottleneck", {})
        rk = st.get("risk", {})
        ql = st.get("quality", {})

        count = int(ppl.get("current_count", 0))
        inflow = int(ppl.get("inflow", 0))
        outflow = int(ppl.get("outflow", 0))
        occ_pct = float(ppl.get("occupancy_threshold_pct", 0.0))
        speed = float(mov.get("avg_speed_px_sec", 0.0))
        risk_score = float(rk.get("risk_score", 0.0))
        risk_prob = float(rk.get("risk_probability_pct", 0.0))
        risk_level = rk.get("risk_level", "NORMAL")

        hazards: List[str] = []
        if cf.get("status") in ("WARNING", "CRITICAL"):
            hazards.append(f"Counter-Flow {cf.get('status')} ({cf.get('opposing_pct', 0)}%)")
        if sg.get("status") in ("WARNING", "CRITICAL"):
            hazards.append(f"Sudden Surge {sg.get('status')} (+{sg.get('pct_change', 0)}%)")
        if bn.get("status") in ("WARNING", "CRITICAL"):
            hazards.append(f"Bottleneck {bn.get('status')} (Score {bn.get('bottleneck_score', 0)})")
        if occ_pct >= 65.0:
            hazards.append(f"High Occupancy ({occ_pct}%)")
        if ql.get("quality_label") == "POOR":
            hazards.append(f"Feed Reliability Issue ({', '.join(ql.get('issues', []))})")

        in_danger = proc_status == "PROCESSING" and (risk_level in ("WARNING", "CRITICAL") or bool(rk.get("siren_recommended")) or len(hazards) > 0)
        danger_reason = "; ".join(hazards) if hazards else ("Normal flow" if proc_status == "PROCESSING" else f"Camera {proc_status}")

        if proc_status != "PROCESSING":
            interpretation = f"{cid} ({c.get('zone_name', '')}): Camera is {proc_status}. Assign or start a feed to begin live AI interpretation."
        elif risk_level == "CRITICAL" or rk.get("siren_recommended"):
            interpretation = (
                f"DANGER on {cid} ({ghat_map.get(c['ghat_id'], c['ghat_id'])} — {c.get('zone_name', '')}): "
                f"{count} people (+{inflow}/-{outflow}), {danger_reason}. Risk probability {risk_prob}%. "
                f"Stop incoming crowd entry and transfer alert to Police Desk."
            )
        elif risk_level == "WARNING" or hazards:
            interpretation = (
                f"CAUTION on {cid} ({c.get('zone_name', '')}): {count} people moving at {speed} px/s, "
                f"{danger_reason}. Risk probability {risk_prob}% ({rk.get('trend', 'STABLE')}). Verify feed & prepare entry throttling."
            )
        else:
            interpretation = (
                f"SAFE / NORMAL on {cid} ({c.get('zone_name', '')}): {count} people detected (+{inflow}/-{outflow}), "
                f"avg speed {speed} px/s, Risk probability {risk_prob}%."
            )

        rows.append(
            {
                "camera_id": cid,
                "name": c["name"],
                "ghat_id": c["ghat_id"],
                "ghat_name": ghat_map.get(c["ghat_id"], c["ghat_id"]),
                "zone_name": c.get("zone_name", ""),
                "processing_status": proc_status,
                "fps": st.get("fps", 0.0),
                "people_count": count,
                "inflow": inflow,
                "outflow": outflow,
                "net_accumulation": int(ppl.get("net_accumulation", 0)),
                "occupancy_pct": occ_pct,
                "avg_speed_px_sec": speed,
                "dominant_angle_deg": float(mov.get("dominant_angle_deg", 0.0)),
                "counterflow_pct": float(cf.get("opposing_pct", 0.0)),
                "counterflow_status": cf.get("status", "NORMAL"),
                "surge_pct": float(sg.get("pct_change", 0.0)),
                "surge_status": sg.get("status", "NORMAL"),
                "bottleneck_score": float(bn.get("bottleneck_score", 0.0)),
                "bottleneck_status": bn.get("status", "NORMAL"),
                "risk_score": risk_score,
                "risk_probability_pct": risk_prob,
                "risk_level": risk_level,
                "trend": rk.get("trend", "STABLE"),
                "in_danger": in_danger,
                "danger_reason": danger_reason,
                "interpretation": interpretation,
                "last_frame_ts": c.get("last_frame_ts", ""),
            }
        )

    # Sort active/highest risk probability first for danger ranking
    ranked = sorted(
        rows,
        key=lambda r: (1 if r["processing_status"] == "PROCESSING" else 0, r["risk_probability_pct"], r["people_count"]),
        reverse=True,
    )
    active_rows = [r for r in ranked if r["processing_status"] == "PROCESSING"]
    danger_rows = [r for r in active_rows if r["in_danger"]]
    highest = active_rows[0] if active_rows else None

    if not active_rows:
        comp_summary = "No cameras are currently processing. Start 1 or all 4 simultaneous cameras in Live Monitoring to compare live crowd risk probabilities."
    elif danger_rows:
        top_names = ", ".join(f"{r['camera_id']} ({r['risk_probability_pct']}% - {r['danger_reason']})" for r in danger_rows)
        comp_summary = f"ALERT: {len(danger_rows)} of {len(active_rows)} active camera(s) in danger -> {top_names}."
    else:
        comp_summary = (
            f"All {len(active_rows)} active cameras are operating safely. "
            f"Highest observed load: {highest['camera_id']} ({highest['people_count']} people, {highest['risk_probability_pct']}% risk probability)."
        )

    return {
        "cameras": ranked,
        "total_active": len(active_rows),
        "total_people_across_active": sum(r["people_count"] for r in active_rows),
        "cameras_in_danger": danger_rows,
        "highest_danger_camera": highest,
        "comparison_summary": comp_summary,
        "timestamp": utc_now_iso(),
    }


@app.get("/api/system/overview")
def api_overview() -> Dict[str, Any]:
    return _build_dashboard_data()


@app.get("/api/twin")
def api_twin() -> Dict[str, Any]:
    dash = _build_dashboard_data()
    ghat_defs = {g["ghat_id"]: g for g in storage.list_ghats()}
    for gs in dash["ghats"]:
        gd = ghat_defs.get(gs["ghat_id"], {})
        gs["twin_bounds"] = gd.get("twin_bounds", {"x": 80, "y": 90, "w": 220, "h": 150})
        gs["raw_zones"] = gd.get("zones", [])

    cameras = storage.list_cameras()
    states = camera_manager.get_all_states()
    cam_nodes = []
    for c in cameras:
        st = states.get(c["camera_id"], {})
        cam_nodes.append(
            {
                **c,
                "processing_status": st.get("processing_status", c.get("status", "IDLE")),
                "people_count": st.get("people", {}).get("current_count", 0),
                "risk_level": st.get("risk", {}).get("risk_level", "NORMAL"),
                "dominant_angle_deg": st.get("movement", {}).get("dominant_angle_deg", 0.0),
                "avg_speed_px_sec": st.get("movement", {}).get("avg_speed_px_sec", 0.0),
                "counterflow_status": st.get("counterflow", {}).get("status", "NORMAL"),
                "bottleneck_status": st.get("bottleneck", {}).get("status", "NORMAL"),
                "surge_status": st.get("surge", {}).get("status", "NORMAL"),
            }
        )

    return {
        **dash,
        "cameras": cam_nodes,
        "gateways": storage.list_gateways(),
        "sensors": storage.list_sensors(),
    }


# ---- Cameras & Live Video ----
@app.get("/api/videos")
def api_list_videos() -> Dict[str, Any]:
    vids = []
    for ext in ("*.mp4", "*.avi", "*.mov", "*.mkv", "*.webm"):
        for p in VIDEOS_DIR.glob(ext):
            vids.append({"filename": p.name, "uri": f"videos/{p.name}", "size_mb": round(p.stat().st_size / (1024 * 1024), 2)})
    vids.sort(key=lambda x: x["filename"])
    return {"videos": vids}


@app.get("/api/cameras/compare")
def api_compare_cameras() -> Dict[str, Any]:
    return _build_camera_comparison()


@app.post("/api/cameras/batch-control")
def api_batch_control_cameras(body: BatchCameraControl) -> Dict[str, Any]:
    act = body.action.lower()
    if act == "stop_all":
        camera_manager.stop_all()
        storage.add_audit("Operator", "control-room", "BATCH_STOP_CAMERAS", "ALL", "")
        return {"stopped": True}
    if act == "start_all":
        started = []
        default_demo_videos = [
            "videos/sample_normal_crowd.avi",
            "videos/test_counterflow.mp4",
            "videos/test_sudden_surge.mp4",
            "videos/test_bottleneck.mp4",
        ]
        items = body.cameras
        if not items:
            cams = storage.list_cameras()[:4]
            items = [
                BatchCameraItem(
                    camera_id=c["camera_id"],
                    source_type=(c["source_type"] if c["source_type"] != "unassigned" and c["source_uri"] else "video_file"),
                    source_uri=(c["source_uri"] if c["source_type"] != "unassigned" and c["source_uri"] else default_demo_videos[idx % len(default_demo_videos)]),
                    loop_video=True,
                )
                for idx, c in enumerate(cams)
            ]
        for idx, item in enumerate(items):
            cam = storage.get_camera(item.camera_id)
            if not cam:
                continue
            st_type = item.source_type or (cam["source_type"] if cam["source_type"] != "unassigned" and cam["source_uri"] else "video_file")
            st_uri = item.source_uri or (cam["source_uri"] if cam["source_uri"] else default_demo_videos[idx % len(default_demo_videos)])
            camera_manager.start_camera(item.camera_id, st_type, st_uri, loop_video=item.loop_video)
            started.append({"camera_id": item.camera_id, "source_type": st_type, "source_uri": st_uri})
        storage.add_audit("Operator", "control-room", "BATCH_START_CAMERAS", f"{len(started)} cameras", ", ".join(s["camera_id"] for s in started))
        return {"started": started}
    raise HTTPException(status_code=400, detail="Unsupported batch action")


@app.get("/api/cameras")
def api_list_cameras() -> Dict[str, Any]:
    cams = storage.list_cameras()
    states = camera_manager.get_all_states()
    merged = []
    for c in cams:
        st = states.get(c["camera_id"], {})
        merged.append({**c, "runtime": st})
    return {"cameras": merged}


@app.post("/api/cameras")
def api_upsert_camera(payload: CameraUpsert) -> Dict[str, Any]:
    cam = storage.upsert_camera(payload.model_dump())
    camera_manager._sync_workers()
    storage.add_audit("Administrator", "control-room", "UPSERT_CAMERA", payload.camera_id, payload.name)
    return {"camera": cam}


@app.delete("/api/cameras/{camera_id}")
def api_delete_camera(camera_id: str) -> Dict[str, Any]:
    camera_manager.stop_camera(camera_id)
    storage.delete_camera(camera_id)
    storage.add_audit("Administrator", "control-room", "DELETE_CAMERA", camera_id, "")
    return {"deleted": True}


@app.post("/api/cameras/{camera_id}/upload")
async def api_upload_video(
    camera_id: str,
    file: UploadFile = File(...),
    auto_start: bool = Form(True),
) -> Dict[str, Any]:
    cam = storage.get_camera(camera_id)
    if not cam:
        raise HTTPException(status_code=404, detail="Camera not found")
    safe_name = f"{camera_id}_{Path(file.filename or 'upload.mp4').name}"
    dest = VIDEOS_DIR / safe_name
    with open(dest, "wb") as out:
        shutil.copyfileobj(file.file, out)

    rel_uri = f"videos/{safe_name}"
    storage.add_audit("Operator", "control-room", "UPLOAD_VIDEO", camera_id, safe_name)
    if auto_start:
        camera_manager.start_camera(camera_id, "video_file", rel_uri, loop_video=True)
    else:
        cam["source_type"] = "video_file"
        cam["source_uri"] = rel_uri
        storage.upsert_camera(cam)
    return {"uploaded": True, "uri": rel_uri, "filename": safe_name}


@app.post("/api/cameras/{camera_id}/control")
def api_control_camera(camera_id: str, body: CameraControl) -> Dict[str, Any]:
    cam = storage.get_camera(camera_id)
    if not cam:
        raise HTTPException(status_code=404, detail="Camera not found")
    worker = camera_manager.get_worker(camera_id)
    if body.risk_window_sec is not None:
        worker.risk_window_sec = float(body.risk_window_sec)

    act = body.action.lower()
    if act == "start":
        st_type = body.source_type or cam.get("source_type", "unassigned")
        st_uri = body.source_uri if body.source_uri is not None else cam.get("source_uri", "")
        if st_type == "unassigned" or (st_type in ("video_file", "rtsp") and not st_uri):
            raise HTTPException(status_code=400, detail="Select a video file, webcam, or RTSP stream before starting.")
        res = camera_manager.start_camera(camera_id, st_type, st_uri, loop_video=body.loop_video)
        storage.add_audit("Operator", "control-room", "START_CAMERA", camera_id, f"{st_type}:{st_uri}")
        return res
    elif act == "pause":
        camera_manager.pause_camera(camera_id)
        return {"status": "PAUSED"}
    elif act == "resume":
        camera_manager.resume_camera(camera_id)
        return {"status": "PROCESSING"}
    elif act == "stop":
        camera_manager.stop_camera(camera_id)
        storage.add_audit("Operator", "control-room", "STOP_CAMERA", camera_id, "")
        return {"status": "IDLE"}
    raise HTTPException(status_code=400, detail="Invalid control action")


@app.get("/api/cameras/{camera_id}/state")
def api_camera_state(camera_id: str) -> Dict[str, Any]:
    cam = storage.get_camera(camera_id)
    if not cam:
        raise HTTPException(status_code=404, detail="Camera not found")
    worker = camera_manager.get_worker(camera_id)
    return {"camera": cam, "runtime": worker.get_snapshot_state()}


@app.get("/api/cameras/{camera_id}/frame/{kind}")
def api_camera_frame(camera_id: str, kind: str = "annotated") -> Response:
    worker = camera_manager.get_worker(camera_id)
    jpg = worker.latest_raw_jpg if kind == "raw" else worker.latest_annotated_jpg
    if not jpg:
        return Response(status_code=204)
    return Response(content=jpg, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.get("/api/cameras/{camera_id}/stream/{kind}")
def api_camera_mjpeg(camera_id: str, kind: str = "annotated") -> StreamingResponse:
    worker = camera_manager.get_worker(camera_id)

    def _gen():
        while True:
            jpg = worker.latest_raw_jpg if kind == "raw" else worker.latest_annotated_jpg
            if jpg:
                yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n"
            time.sleep(0.11)

    return StreamingResponse(_gen(), media_type="multipart/x-mixed-replace; boundary=frame")


@app.get("/api/cameras/{camera_id}/heatmap")
def api_camera_heatmap(
    camera_id: str,
    mode: str = Query("density"),
    window_sec: float = Query(60.0),
    view_mode: str = Query("overlay"),
) -> Response:
    worker = camera_manager.get_worker(camera_id)
    jpg = worker.render_heatmap_jpeg(mode=mode, window_sec=window_sec, view_mode=view_mode)
    if not jpg:
        return Response(status_code=204)
    return Response(content=jpg, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.post("/api/cameras/{camera_id}/send-heatmap")
def api_send_heatmap_to_control_center(camera_id: str, body: HeatmapDispatchRequest) -> Dict[str, Any]:
    cam = storage.get_camera(camera_id)
    if not cam:
        raise HTTPException(status_code=404, detail="Camera not found")
    worker = camera_manager.get_worker(camera_id)
    hm_path = worker.heatmap.save_snapshot(
        camera_id=camera_id,
        mode=body.mode,
        window_sec=body.window_sec,
        view_mode="spatial_map",
        roi_polygon=cam.get("roi_polygon"),
        counting_line=cam.get("counting_line"),
    )
    if not hm_path:
        raise HTTPException(status_code=500, detail="Unable to render spatial heatmap map")

    cmp_data = _build_camera_comparison()
    cam_row = next((r for r in cmp_data["cameras"] if r["camera_id"] == camera_id), {})
    ts = utc_now_iso()
    dispatch_id = f"HMAP-{time.strftime('%H%M%S')}-{camera_id}"
    dispatch = {
        "dispatch_id": dispatch_id,
        "timestamp": ts,
        "camera_id": camera_id,
        "ghat_id": cam["ghat_id"],
        "ghat_name": cam_row.get("ghat_name", cam["ghat_id"]),
        "heatmap_mode": body.mode,
        "window_sec": body.window_sec,
        "heatmap_path": hm_path,
        "people_count": cam_row.get("people_count", 0),
        "inflow": cam_row.get("inflow", 0),
        "outflow": cam_row.get("outflow", 0),
        "occupancy_pct": cam_row.get("occupancy_pct", 0.0),
        "risk_probability_pct": cam_row.get("risk_probability_pct", 0.0),
        "risk_level": cam_row.get("risk_level", "NORMAL"),
        "interpretation": cam_row.get("interpretation", ""),
        "sent_by": body.role,
    }
    storage.insert_heatmap_dispatch(dispatch)
    storage.add_audit(
        user_role=body.role,
        actor=body.actor,
        action="SEND_HEATMAP_TO_CONTROL_CENTER",
        target=camera_id,
        details=f"{body.mode} map ({body.window_sec}s) -> {hm_path}",
    )
    if dispatch["risk_level"] in ("WARNING", "CRITICAL"):
        alert_manager.create_alert(
            ghat_id=dispatch["ghat_id"],
            ghat_name=dispatch["ghat_name"],
            camera_id=camera_id,
            detection_type="CROWD_ACCUMULATION",
            risk_level=dispatch["risk_level"],
            affected_region=cam.get("zone_name", camera_id),
            crowd_count=dispatch["people_count"],
            heatmap_path=hm_path,
            evidence={"source": "Live Spatial Heatmap Map Dispatch", "dispatch_id": dispatch_id, "risk_probability_pct": dispatch["risk_probability_pct"]},
            custom_dedup=f"hmap-dispatch:{dispatch_id}",
        )
    return {"sent": True, "dispatch": dispatch}


@app.get("/api/control-center/heatmaps")
def api_list_control_center_heatmaps() -> Dict[str, Any]:
    return {"dispatches": storage.list_heatmap_dispatches(limit=30)}


# ---- Alerts & Incidents ----
@app.get("/api/alerts")
def api_list_alerts(
    ghat_id: Optional[str] = None,
    camera_id: Optional[str] = None,
    risk_level: Optional[str] = None,
    detection_type: Optional[str] = None,
    status: Optional[str] = None,
) -> Dict[str, Any]:
    alerts = storage.list_alerts(
        ghat_id=ghat_id or None,
        camera_id=camera_id or None,
        risk_level=risk_level or None,
        detection_type=detection_type or None,
        status=status or None,
    )
    return {"alerts": alerts}


@app.post("/api/alerts/{alert_id}/action")
def api_alert_action(alert_id: str, body: AlertAction) -> Dict[str, Any]:
    upd = alert_manager.transition_alert(
        alert_id=alert_id,
        status=body.status,
        operator_notes=body.operator_notes,
        role=body.role,
        actor=body.actor,
    )
    if not upd:
        raise HTTPException(status_code=404, detail="Alert not found")
    return {"alert": upd}


@app.post("/api/ghats/{ghat_id}/notify-police")
def api_notify_police(ghat_id: str, body: PoliceTransferRequest) -> Dict[str, Any]:
    """Operator-confirmed prior notification / crowd-management transfer to Police Control Desk."""
    dash = _build_dashboard_data()
    gs = next((g for g in dash["ghats"] if g["ghat_id"] == ghat_id), None)
    if not gs:
        raise HTTPException(status_code=404, detail="Ghat not found")
    ts = utc_now_iso()
    evidence = {
        "transfer_target": "Police Crowd Management Control Desk",
        "operator_confirmed": True,
        "timestamp": ts,
        "crowd_count": gs["crowd_count"],
        "entering_inflow": gs["inflow"],
        "leaving_outflow": gs["outflow"],
        "occupancy_pct": gs["occupancy_pct"],
        "risk_probability_pct": gs["risk_probability_pct"],
        "stop_entry_recommended": gs["stop_entry_recommended"],
        "reason": body.reason or gs["advice_headline"],
    }
    alert = alert_manager.create_alert(
        ghat_id=ghat_id,
        ghat_name=gs["name"],
        detection_type="CROWD_ACCUMULATION",
        risk_level="CRITICAL" if gs["stop_entry_recommended"] else "WARNING",
        affected_region=f"{gs['name']} (Police Crowd Management Handoff)",
        crowd_count=gs["crowd_count"],
        evidence=evidence,
        custom_dedup=f"police-transfer:{ghat_id}:{int(time.time() // 5)}",
    )
    storage.add_audit(
        user_role=body.role,
        actor=body.actor,
        action="POLICE_CROWD_TRANSFER",
        target=ghat_id,
        details=f"Count={gs['crowd_count']}, Occ={gs['occupancy_pct']}%, Prob={gs['risk_probability_pct']}%, StopEntry={gs['stop_entry_recommended']}",
    )
    return {"notified": True, "timestamp": ts, "ghat": gs, "alert": alert}


@app.get("/api/incidents")
def api_list_incidents(ghat_id: Optional[str] = None, camera_id: Optional[str] = None) -> Dict[str, Any]:
    return {"incidents": storage.list_incidents(ghat_id=ghat_id or None, camera_id=camera_id or None)}


@app.get("/api/incidents/{incident_id}/stream")
def api_incident_stream(incident_id: str) -> StreamingResponse:
    import cv2

    items = storage.list_incidents(limit=200)
    inc = next((i for i in items if i["incident_id"] == incident_id), None)
    if not inc or not inc.get("full_clip_path"):
        raise HTTPException(status_code=404, detail="Incident clip not found")
    clip_path = BASE_DIR / inc["full_clip_path"]
    if not clip_path.exists():
        raise HTTPException(status_code=404, detail="Clip file missing")

    def _gen():
        cap = cv2.VideoCapture(str(clip_path))
        try:
            while True:
                ok, fr = cap.read()
                if not ok:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    ok, fr = cap.read()
                    if not ok:
                        break
                ok_enc, buf = cv2.imencode(".jpg", fr, [cv2.IMWRITE_JPEG_QUALITY, 82])
                if ok_enc:
                    yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + buf.tobytes() + b"\r\n"
                time.sleep(0.125)
        finally:
            cap.release()

    return StreamingResponse(_gen(), media_type="multipart/x-mixed-replace; boundary=frame")


# ---- LoRa & Sensors ----
@app.get("/api/lora/status")
def api_lora_status() -> Dict[str, Any]:
    return {
        "gateways": storage.list_gateways(),
        "sensors": storage.list_sensors(),
        "packets": lora_manager.get_packet_log(limit=40),
        "hardware": lora_manager.get_hardware_diagnostics(),
    }


@app.post("/api/lora/gateways")
def api_upsert_gateway(gw: GatewayUpsert) -> Dict[str, Any]:
    storage.upsert_gateway(gw.model_dump())
    storage.add_audit("Administrator", "control-room", "UPSERT_LORA_GATEWAY", gw.gateway_id, gw.mode)
    return {"gateways": storage.list_gateways()}


@app.post("/api/lora/simulate")
def api_lora_simulate(body: LoRaSimAction) -> Dict[str, Any]:
    act = body.action
    if act == "pause_sensor":
        lora_manager.simulate_sensor_timeout(body.target_id, True)
    elif act == "resume_sensor":
        lora_manager.simulate_sensor_timeout(body.target_id, False)
    elif act == "disconnect_gateway":
        lora_manager.simulate_gateway_disconnect(body.target_id, True)
    elif act == "reconnect_gateway":
        lora_manager.simulate_gateway_disconnect(body.target_id, False)
    elif act == "inject_reading" and body.value is not None:
        lora_manager.inject_sensor_value(body.target_id, body.value)
    else:
        raise HTTPException(status_code=400, detail="Unsupported simulation action")
    storage.add_audit("Supervisor", "control-room", f"LORA_SIM_{act.upper()}", body.target_id, str(body.value or ""))
    return {"ok": True}


@app.get("/api/sensors/readings")
def api_sensor_readings(sensor_id: Optional[str] = None, limit: int = 80) -> Dict[str, Any]:
    return {"readings": storage.get_sensor_readings(sensor_id=sensor_id or None, limit=limit)}


# ---- Online / Offline Mode ----
@app.get("/api/mode")
def api_get_mode() -> Dict[str, Any]:
    return offline_manager.get_status()


@app.post("/api/mode")
def api_set_mode(body: ModeSwitch) -> Dict[str, Any]:
    return offline_manager.set_mode(body.offline, actor=body.actor, role=body.role)


@app.post("/api/sync")
def api_sync_now() -> Dict[str, Any]:
    return offline_manager.sync_now()


# ---- Analytics & Reports ----
@app.get("/api/analytics")
def api_analytics(
    camera_id: Optional[str] = None,
    ghat_id: Optional[str] = None,
    detection_type: Optional[str] = None,
    since_minutes: Optional[float] = None,
) -> Dict[str, Any]:
    since_ep = (time.time() - since_minutes * 60.0) if since_minutes else None
    return analytics_engine.get_summary(
        camera_id=camera_id or None,
        ghat_id=ghat_id or None,
        detection_type=detection_type or None,
        since_epoch=since_ep,
    )


@app.get("/api/analytics/export/csv")
def api_export_csv(camera_id: Optional[str] = None, ghat_id: Optional[str] = None) -> Response:
    csv_text = analytics_engine.export_csv(camera_id=camera_id or None, ghat_id=ghat_id or None)
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=rakshak_analytics.csv"},
    )


@app.get("/api/analytics/export/pdf")
def api_export_pdf(camera_id: Optional[str] = None, ghat_id: Optional[str] = None) -> FileResponse:
    pdf_path = analytics_engine.export_pdf(camera_id=camera_id or None, ghat_id=ghat_id or None)
    return FileResponse(path=str(pdf_path), media_type="application/pdf", filename=pdf_path.name)


# ---- Settings, Audit & Backup ----
@app.get("/api/settings")
def api_get_settings() -> Dict[str, Any]:
    return {
        "system": storage.get_setting("system"),
        "thresholds": storage.get_setting("thresholds"),
        "ghats": storage.list_ghats(),
        "backups": storage.list_backups(),
        "audit": storage.list_audit(limit=80),
    }


@app.put("/api/settings")
def api_update_settings(body: SettingsUpdate) -> Dict[str, Any]:
    if body.system:
        storage.update_setting("system", body.system)
    if body.thresholds:
        storage.update_setting("thresholds", body.thresholds)
    if body.ghat_threshold:
        gt = body.ghat_threshold
        storage.update_ghat_threshold(
            gt["ghat_id"],
            int(gt["operational_threshold"]),
            int(gt["estimated_capacity"]) if gt.get("estimated_capacity") else None,
        )
    storage.add_audit(body.role, body.actor, "UPDATE_SETTINGS", "config", "Updated thresholds/settings")
    return api_get_settings()


@app.post("/api/backup")
def api_create_backup() -> Dict[str, Any]:
    path = storage.create_backup()
    storage.add_audit("Administrator", "control-room", "CREATE_BACKUP", path, "")
    return {"backup_path": path, "backups": storage.list_backups()}


@app.post("/api/restore")
def api_restore_backup(filename: str = Query(...)) -> Dict[str, Any]:
    ok = storage.restore_backup(filename)
    if not ok:
        raise HTTPException(status_code=404, detail="Backup file not found")
    storage.add_audit("Administrator", "control-room", "RESTORE_BACKUP", filename, "")
    return {"restored": True}


if __name__ == "__main__":
    uvicorn.run("app:app", host="127.0.0.1", port=8000, reload=False, log_level="info")
