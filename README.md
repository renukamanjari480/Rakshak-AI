# RAKSHAK AI — Godavari Pushkaralu 2027
### Intelligent Crowd Safety, Monitoring and Early Warning System

RAKSHAK AI is a working AI-powered crowd monitoring, movement analytics, and early-warning web application built for **Godavari Pushkaralu 2027**. It processes real uploaded videos (`.mp4`, `.avi`), webcams, and RTSP streams using **YOLO11n** and **ByteTrack**,**Optical Flow**, computes crowd counts, movement vectors, heatmaps, abnormal crowd indicators, explainable risk scores, actionable operator alerts, incident video replays, and modular LoRa/sensor telemetry — with full **Online and Offline** edge operation backed by SQLite.

---

## Project Architecture

```text
RakshakAI/
├── app.py                     # Single-command FastAPI server & orchestrator
├── requirements.txt           # Python dependencies
├── README.md
├── config/
│   └── default_config.json    # Demo ghats, cameras, pathways, LoRa gateways & sensors
├── backend/
│   ├── detection.py           # YOLO11n (PyTorch + ONNX CPU fallback) & feed quality checks
│   ├── tracking.py            # Per-camera isolated ByteTrack multi-object tracking
│   ├── movement.py            # Footpoints, velocity vectors, speed, dwell time, optical flow
│   ├── people_count.py        # People counting, line-crossing inflow/outflow, queue & occupancy
│   ├── counterflow.py         # Opposing pedestrian flow detector
│   ├── surge.py               # Rolling-baseline sudden crowd surge detector
│   ├── bottleneck.py          # ROI accumulation & restricted-movement bottleneck detector
│   ├── heatmap.py             # OpenCV Density, Movement Flow & Risk Zone heatmaps
│   ├── behaviour_analysis.py  # Crowd-level running, rapid turn, ground-posture & dispersal checks
│   ├── risk_engine.py         # Multi-factor explainable rule-based risk engine
│   ├── alert_manager.py       # Alert lifecycle, suggested responses, escalation & diversion routes
│   ├── camera_manager.py      # Multi-camera background processing & live MJPEG streams
│   ├── lora_gateway.py        # Modular LoRa serial hardware + labeled simulation engine
│   ├── sensor_manager.py      # Environmental sensor timeout monitor & physical inspection alerts
│   ├── offline_manager.py     # Online/Offline operating mode & duplicate-free sync
│   ├── analytics.py           # SQLite-backed analytics, CSV export & ReportLab PDF reports
│   ├── incident_replay.py     # Pre/post alert video clip recording & retention enforcement
│   └── storage.py             # Thread-safe SQLite persistence, backups & audit log
├── frontend/                  # Responsive dark-blue control-room UI (13 functional tabs)
│   ├── index.html
│   ├── app.js
│   ├── styles/theme.css
│   ├── components/            # i18n (EN/Telugu), Canvas charts, Interactive SVG AI Twin
│   ├── pages/                 # Modular tab renderers (Tabs 1–13)
│   └── assets/logo.svg
├── models/                    # Local cached weights (yolo11n.pt, yolov8n.onnx) for offline use
├── videos/                    # Uploaded & scenario test videos
├── outputs/                   # Saved heatmaps, camera snapshots, incident clips & PDF reports
├── data/                      # Local SQLite database (rakshak.db) & backups
└── tests/
    ├── generate_scenarios.py  # Generates counter-flow, surge, bottleneck & night test videos
    └── test_pipeline.py       # End-to-end automated verification suite
```

---

## Installation & Model Setup

1. **Install Python dependencies** (Python 3.10+ recommended):
   ```bash
   pip install -r requirements.txt
   ```
2. **Model Weights (Offline Ready)**:
   - On first run with internet access, `models/yolo11n.pt` is automatically cached locally.
   - Once cached in `models/`, RAKSHAK AI runs **100% offline** with no internet connection required.

---

## One-Command Launch

From the project root directory, run:

```bash
python app.py
```

Then open your browser at:
**http://127.0.0.1:8000**

---

## Hackathon Jury Demonstration Workflow

1. **Command Dashboard**: Inspect the multi-ghat safety overview (clearly labeled as configurable demonstration locations) and open monitoring for **Rajamahendravaram Main Ghat**.
2. **Live Monitoring (`videos/` included)**:
   - Select `CAM-RMV-01` and pick `videos/sample_normal_crowd.avi` (or upload any `.mp4`/`.avi` video) → click **Start Processing**.
   - Observe live YOLO11n bounding boxes, ByteTrack tracking IDs, movement direction arrows, people count, inflow/outflow, and side-by-side Original vs AI Processed views.
3. **Crowd Heatmaps**: Open **Crowd Heatmaps** and switch between **Crowd Density**, **Movement Flow**, and **Risk Zone** heatmaps across `30s`, `1m`, `5m`, and `15m` windows.
4. **Abnormal Movement Scenarios**: Test `CAM-RMV-02` or `CAM-RMV-01` with:
   - `videos/test_counterflow.mp4` → triggers **Counter-Flow** detection & alert with heatmap evidence.
   - `videos/test_sudden_surge.mp4` → triggers **Sudden Crowd Surge** alert.
   - `videos/test_bottleneck.mp4` → triggers **Bottleneck** alert & **Safe Route Diversion** advisory.
   - `videos/test_low_visibility_night.mp4` → triggers **Low Visibility** warning (never falsely escalated as a crowd emergency).
5. **AI Twin**: Inspect live ghat density, camera flow arrows, LoRa gateways, and sensors on the Godavari riverfront twin.
6. **Alert Centre & Incident Replay**: Acknowledge, add notes, resolve alerts, and replay pre/post incident video clips in **Incident Replay**.
7. **Online / Offline Mode**: Switch to **Offline Mode**, verify processing & local SQLite alert buffering continue uninterrupted, then switch back to **Online Mode** and observe duplicate-free synchronisation.
8. **LoRa & Sensors**: Simulate a sensor timeout (`Simulate Timeout` button) to observe `NOT_RESPONDING` status and automatic `SENSOR_FAILURE` inspection alerting.
9. **Analytics & Reports**: View live SQLite charts and export **CSV** or **PDF** reports.

---

## Physical LoRa Hardware Integration Interface

Gateways in `config/default_config.json` (or via the UI) support `mode: "serial_hardware"` with `serial_port` (e.g., `COM3` or `/dev/ttyUSB0`) at `115200` baud. Expected CSV packet line format from a LoRa receiver microcontroller:

```text
SENSOR_ID,VALUE,BATTERY_PCT,EMERGENCY_FLAG
```
Example: `SEN-RMV-TEMP-01,31.4,94.0,0`

Video streams are never transmitted over LoRa.

---

## Privacy & Reliability Guarantees

- **No facial recognition or personal identity tracking** — analysis operates strictly on anonymous bounding boxes and crowd-level kinematics.
- **No automated crowd control or police dispatch** — all high-risk alerts and diversion advisories require human operator verification.
- **Simulation vs Real Data** — demonstration ghat capacities and simulated LoRa readings are explicitly labeled; all video counts, tracks, heatmaps, and telemetry are generated from actual AI processing.

---

## Running Automated Tests

```bash
python -m tests.test_pipeline
```
