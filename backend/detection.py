"""Person detection (YOLO11n PyTorch + ONNXRuntime YOLO) and camera frame quality assessment."""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np


BASE_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = BASE_DIR / "models"


@dataclass
class Detection:
    bbox: Tuple[float, float, float, float]  # x1, y1, x2, y2
    confidence: float
    class_id: int = 0


def assess_frame_quality(
    frame: np.ndarray,
    prev_gray: Optional[np.ndarray],
    last_motion_ts: float,
    now_ts: float,
    thresholds: Dict[str, Any],
) -> Tuple[Dict[str, Any], np.ndarray, float]:
    """Evaluate frame visibility and feed integrity (frozen, blocked, blurred, low-light)."""
    small = cv2.resize(frame, (320, 180))
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)

    brightness = float(np.mean(gray))
    contrast_std = float(np.std(gray))
    lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())

    freeze_sec = float(thresholds.get("camera_freeze_sec", 6.0))
    blur_min = float(thresholds.get("blur_laplacian_min", 35.0))
    bright_min = float(thresholds.get("low_light_brightness_min", 38.0))
    blocked_std_min = float(thresholds.get("blocked_std_min", 10.0))

    frame_diff = 999.0
    if prev_gray is not None and prev_gray.shape == gray.shape:
        frame_diff = float(np.mean(cv2.absdiff(gray, prev_gray)))

    if frame_diff > 0.65:
        last_motion_ts = now_ts

    is_frozen = (now_ts - last_motion_ts) >= freeze_sec and prev_gray is not None
    is_blocked = contrast_std < blocked_std_min
    is_blurred = (not is_blocked) and (lap_var < blur_min)
    is_low_light = (not is_blocked) and (brightness < bright_min)

    issues = []
    if is_frozen:
        issues.append("FROZEN")
    if is_blocked:
        issues.append("BLOCKED")
    if is_blurred:
        issues.append("BLURRED")
    if is_low_light:
        issues.append("LOW_LIGHT")

    quality_label = "GOOD" if not issues else ("POOR" if (is_blocked or is_frozen) else "DEGRADED")

    return (
        {
            "frozen": is_frozen,
            "blocked": is_blocked,
            "blurred": is_blurred,
            "low_light": is_low_light,
            "brightness": round(brightness, 1),
            "contrast_std": round(contrast_std, 1),
            "sharpness": round(lap_var, 1),
            "frame_diff": round(frame_diff, 2),
            "issues": issues,
            "quality_label": quality_label,
        },
        gray,
        last_motion_ts,
    )


def _letterbox(img: np.ndarray, new_shape: int = 640) -> Tuple[np.ndarray, float, Tuple[float, float]]:
    h, w = img.shape[:2]
    r = min(new_shape / h, new_shape / w)
    new_unpad = (int(round(w * r)), int(round(h * r)))
    dw = (new_shape - new_unpad[0]) / 2.0
    dh = (new_shape - new_unpad[1]) / 2.0
    if (w, h) != new_unpad:
        img = cv2.resize(img, new_unpad, interpolation=cv2.INTER_LINEAR)
    top, bottom = int(round(dh - 0.1)), int(round(dh + 0.1))
    left, right = int(round(dw - 0.1)), int(round(dw + 0.1))
    img = cv2.copyMakeBorder(img, top, bottom, left, right, cv2.BORDER_CONSTANT, value=(114, 114, 114))
    return img, r, (dw, dh)


class PersonDetector:
    """Thread-safe YOLO person detector (Ultralytics YOLO11n PyTorch with ONNXRuntime YOLO CPU fallback)."""

    def __init__(self, model_path: Optional[Path] = None, conf_default: float = 0.35, iou_default: float = 0.45):
        MODELS_DIR.mkdir(parents=True, exist_ok=True)
        self.model_path = Path(model_path) if model_path else (MODELS_DIR / "yolo11n.pt")
        self.onnx_path = MODELS_DIR / "yolo11n.onnx"
        if not self.onnx_path.exists():
            alt = MODELS_DIR / "yolov8n.onnx"
            if alt.exists():
                self.onnx_path = alt

        self.conf_default = conf_default
        self.iou_default = iou_default
        self._pt_model = None
        self._ort_session = None
        self._ort_input_name = "images"
        self._backend_name = "unloaded"
        self._device = "cpu"
        self._lock = threading.Lock()
        self._load_error: Optional[str] = None

    @property
    def device(self) -> str:
        return f"{self._device} ({self._backend_name})"

    @property
    def is_loaded(self) -> bool:
        return self._pt_model is not None or self._ort_session is not None

    @property
    def load_error(self) -> Optional[str]:
        return self._load_error

    def ensure_loaded(self, offline_mode: bool = False) -> bool:
        with self._lock:
            if self.is_loaded:
                return True

            # 1. Try Ultralytics YOLO11n PyTorch
            try:
                import torch
                from ultralytics import YOLO

                self._device = "cuda" if torch.cuda.is_available() else "cpu"
                if self.model_path.exists():
                    self._pt_model = YOLO(str(self.model_path))
                elif not offline_mode:
                    os.environ.setdefault("YOLO_VERBOSE", "False")
                    tmp = YOLO("yolo11n.pt")
                    src = Path("yolo11n.pt")
                    if src.exists() and not self.model_path.exists():
                        src.replace(self.model_path)
                        self._pt_model = YOLO(str(self.model_path))
                    else:
                        self._pt_model = tmp
                if self._pt_model is not None:
                    self._backend_name = "YOLO11n-PyTorch"
                    self._load_error = None
                    return True
            except Exception as pt_exc:
                pt_err = str(pt_exc)
            else:
                pt_err = "PyTorch weights missing in offline mode"

            # 2. Try ONNXRuntime YOLO (runs on CPU without PyTorch/CUDA/VC++2022 dependency)
            try:
                import onnxruntime as ort

                candidate = None
                for fname in ("yolo11n.onnx", "yolov8n.onnx"):
                    p = MODELS_DIR / fname
                    if p.exists():
                        candidate = p
                        break

                if candidate is None and not offline_mode:
                    import requests
                    url = "https://huggingface.co/Kalray/yolov8/resolve/main/yolov8n.onnx"
                    r = requests.get(url, timeout=60)
                    r.raise_for_status()
                    candidate = MODELS_DIR / "yolov8n.onnx"
                    candidate.write_bytes(r.content)

                if candidate is not None and candidate.exists():
                    self._ort_session = ort.InferenceSession(str(candidate), providers=["CPUExecutionProvider"])
                    self._ort_input_name = self._ort_session.get_inputs()[0].name
                    self._device = "cpu"
                    self._backend_name = f"ONNX-{candidate.stem}"
                    self._load_error = None
                    return True
                self._load_error = f"PyTorch failed ({pt_err}) and no local ONNX model found."
                return False
            except Exception as ort_exc:
                self._load_error = f"PyTorch ({pt_err}) & ONNX ({ort_exc}) failed."
                return False

    def _extract_pt_boxes(
        self,
        result: Any,
        offset_x: float = 0.0,
        offset_y: float = 0.0,
        min_w: float = 4.0,
        min_h: float = 7.0,
    ) -> List[Detection]:
        detections: List[Detection] = []
        if result is None or result.boxes is None or len(result.boxes) == 0:
            return detections
        xyxy = result.boxes.xyxy.cpu().numpy()
        confs = result.boxes.conf.cpu().numpy()
        for box, score in zip(xyxy, confs):
            x1, y1, x2, y2 = [float(v) for v in box]
            if (x2 - x1) >= min_w and (y2 - y1) >= min_h:
                detections.append(
                    Detection(
                        bbox=(x1 + offset_x, y1 + offset_y, x2 + offset_x, y2 + offset_y),
                        confidence=float(score),
                        class_id=0,
                    )
                )
        return detections

    def _nms_merge(self, detections: List[Detection], score_thresh: float, iou_thresh: float) -> List[Detection]:
        if len(detections) <= 1:
            return detections
        boxes_xywh = [
            [d.bbox[0], d.bbox[1], max(1.0, d.bbox[2] - d.bbox[0]), max(1.0, d.bbox[3] - d.bbox[1])]
            for d in detections
        ]
        scores = [d.confidence for d in detections]
        indices = cv2.dnn.NMSBoxes(boxes_xywh, scores, score_thresh, iou_thresh)
        if len(indices) == 0:
            return []
        return [detections[int(i)] for i in np.array(indices).flatten()]

    def _build_tiles(self, frame: np.ndarray, overlap: float = 0.16) -> List[Tuple[np.ndarray, float, float]]:
        h, w = frame.shape[:2]
        tw = int(round(w * (0.5 + overlap * 0.5)))
        th = int(round(h * (0.5 + overlap * 0.5)))
        xs = [0, max(0, w - tw)]
        ys = [0, max(0, h - th)]
        tiles: List[Tuple[np.ndarray, float, float]] = []
        for y0 in ys:
            for x0 in xs:
                crop = frame[y0 : min(h, y0 + th), x0 : min(w, x0 + tw)]
                if crop.size > 0:
                    tiles.append((crop, float(x0), float(y0)))
        return tiles

    def detect(
        self,
        frame: np.ndarray,
        conf_threshold: Optional[float] = None,
        iou_threshold: Optional[float] = None,
        imgsz: int = 640,
        offline_mode: bool = False,
        dense_crowd: bool = False,
    ) -> List[Detection]:
        if frame is None or frame.size == 0:
            return []
        if not self.ensure_loaded(offline_mode=offline_mode):
            return []

        conf = float(conf_threshold if conf_threshold is not None else self.conf_default)
        iou = float(iou_threshold if iou_threshold is not None else self.iou_default)

        if dense_crowd:
            conf = min(conf, 0.22)
            iou = max(iou, 0.55)

        h, w = frame.shape[:2]
        use_tiles = dense_crowd and w >= 480 and h >= 270

        if self._pt_model is not None:
            all_dets: List[Detection] = []
            global_imgsz = max(imgsz, 960) if dense_crowd else imgsz
            with self._lock:
                results = self._pt_model.predict(
                    source=frame,
                    classes=[0],
                    conf=conf,
                    iou=iou,
                    imgsz=global_imgsz,
                    max_det=1000,
                    device=self._device,
                    verbose=False,
                )
                if results:
                    all_dets.extend(self._extract_pt_boxes(results[0]))

                if use_tiles:
                    tiles = self._build_tiles(frame)
                    tile_imgs = [t[0] for t in tiles]
                    tile_results = self._pt_model.predict(
                        source=tile_imgs,
                        classes=[0],
                        conf=conf,
                        iou=iou,
                        imgsz=640,
                        max_det=500,
                        device=self._device,
                        verbose=False,
                    )
                    for res, (_, ox, oy) in zip(tile_results, tiles):
                        all_dets.extend(self._extract_pt_boxes(res, offset_x=ox, offset_y=oy))

            if use_tiles:
                return self._nms_merge(all_dets, score_thresh=conf, iou_thresh=max(iou, 0.52))
            return all_dets

        all_dets = self._detect_onnx(frame, conf=conf, iou=iou)
        if use_tiles:
            for crop, ox, oy in self._build_tiles(frame):
                for d in self._detect_onnx(crop, conf=conf, iou=iou):
                    all_dets.append(
                        Detection(
                            bbox=(d.bbox[0] + ox, d.bbox[1] + oy, d.bbox[2] + ox, d.bbox[3] + oy),
                            confidence=d.confidence,
                            class_id=0,
                        )
                    )
            return self._nms_merge(all_dets, score_thresh=conf, iou_thresh=max(iou, 0.52))
        return all_dets

    def _detect_onnx(self, frame: np.ndarray, conf: float, iou: float) -> List[Detection]:
        h, w = frame.shape[:2]
        padded, ratio, (dw, dh) = _letterbox(frame, 640)
        rgb = cv2.cvtColor(padded, cv2.COLOR_BGR2RGB)
        blob = np.transpose(rgb, (2, 0, 1)).astype(np.float32) / 255.0
        blob = np.expand_dims(blob, axis=0)

        with self._lock:
            outputs = self._ort_session.run(None, {self._ort_input_name: blob})

        preds = outputs[0][0]  # shape (84, 8400)
        if preds.shape[0] < preds.shape[1]:
            preds = preds.T  # shape (8400, 84)

        # Class 0 = person is column index 4
        person_scores = preds[:, 4]
        mask = person_scores >= conf
        if not np.any(mask):
            return []

        filtered = preds[mask]
        scores = person_scores[mask]

        cx = filtered[:, 0]
        cy = filtered[:, 1]
        bw = filtered[:, 2]
        bh = filtered[:, 3]

        x1 = (cx - 0.5 * bw - dw) / ratio
        y1 = (cy - 0.5 * bh - dh) / ratio
        x2 = (cx + 0.5 * bw - dw) / ratio
        y2 = (cy + 0.5 * bh - dh) / ratio

        boxes_xywh = []
        valid_scores = []
        valid_xyxy = []
        for bx1, by1, bx2, by2, sc in zip(x1, y1, x2, y2, scores):
            cx1 = float(np.clip(bx1, 0, w - 1))
            cy1 = float(np.clip(by1, 0, h - 1))
            cx2 = float(np.clip(bx2, 0, w - 1))
            cy2 = float(np.clip(by2, 0, h - 1))
            if (cx2 - cx1) >= 8 and (cy2 - cy1) >= 12:
                boxes_xywh.append([cx1, cy1, cx2 - cx1, cy2 - cy1])
                valid_scores.append(float(sc))
                valid_xyxy.append((cx1, cy1, cx2, cy2))

        if not boxes_xywh:
            return []

        indices = cv2.dnn.NMSBoxes(boxes_xywh, valid_scores, conf, iou)
        detections: List[Detection] = []
        if len(indices) > 0:
            for idx in np.array(indices).flatten():
                detections.append(Detection(bbox=valid_xyxy[idx], confidence=valid_scores[idx], class_id=0))
        return detections
