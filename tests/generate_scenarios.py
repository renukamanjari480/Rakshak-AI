"""Generate realistic scenario test videos using real pedestrian crops extracted from sample_normal_crowd.avi."""

from __future__ import annotations

from pathlib import Path
from typing import List, Tuple

import cv2
import numpy as np

from backend.detection import PersonDetector


BASE_DIR = Path(__file__).resolve().parent.parent
VIDEOS_DIR = BASE_DIR / "videos"


def _extract_person_sprites(source_video: Path, max_sprites: int = 8) -> Tuple[np.ndarray, List[np.ndarray]]:
    det = PersonDetector()
    cap = cv2.VideoCapture(str(source_video))
    sprites: List[np.ndarray] = []
    bg_frame = None

    for idx in range(120):
        ok, frame = cap.read()
        if not ok or frame is None:
            break
        if idx == 0:
            bg_frame = cv2.resize(frame, (854, 480))
        if idx % 15 == 10 and len(sprites) < max_sprites:
            fr = cv2.resize(frame, (854, 480))
            dets = det.detect(fr, conf_threshold=0.55)
            for d in dets:
                x1, y1, x2, y2 = [int(v) for v in d.bbox]
                bw, bh = x2 - x1, y2 - y1
                if 28 <= bw <= 110 and 65 <= bh <= 210:
                    crop = fr[max(0, y1 - 4):min(480, y2 + 4), max(0, x1 - 4):min(854, x2 + 4)].copy()
                    sprites.append(crop)
                    if len(sprites) >= max_sprites:
                        break
    cap.release()
    if bg_frame is None:
        bg_frame = np.full((480, 854, 3), 85, dtype=np.uint8)
    # Create clean ghat-like stone walkway background blended smoothly (remove original pedestrians)
    clean_bg = cv2.GaussianBlur(bg_frame, (55, 55), 0)
    cv2.rectangle(clean_bg, (0, 390), (854, 480), (65, 95, 125), -1)  # River edge
    cv2.putText(clean_bg, "GODAVARI GHAT DEMO CORRIDOR", (18, 462), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (190, 220, 240), 1)
    return clean_bg, sprites


def _paste_sprite(canvas: np.ndarray, sprite: np.ndarray, cx: int, cy: int) -> None:
    sh, sw = sprite.shape[:2]
    x1 = cx - sw // 2
    y1 = cy - sh // 2
    x2 = x1 + sw
    y2 = y1 + sh
    sx1 = max(0, -x1)
    sy1 = max(0, -y1)
    dx1 = max(0, x1)
    dy1 = max(0, y1)
    dx2 = min(canvas.shape[1], x2)
    dy2 = min(canvas.shape[0], y2)
    if dx2 <= dx1 or dy2 <= dy1:
        return
    sx2 = sx1 + (dx2 - dx1)
    sy2 = sy1 + (dy2 - dy1)
    patch = sprite[sy1:sy2, sx1:sx2]
    # Feather edges slightly so sprites blend naturally for YOLO
    mask = np.ones((sy2 - sy1, sx2 - sx1, 1), dtype=np.float32)
    mask[:3, :] *= 0.4
    mask[-3:, :] *= 0.4
    mask[:, :3] *= 0.4
    mask[:, -3:] *= 0.4
    roi = canvas[dy1:dy2, dx1:dx2].astype(np.float32)
    canvas[dy1:dy2, dx1:dx2] = (roi * (1.0 - mask) + patch.astype(np.float32) * mask).astype(np.uint8)


def generate_all() -> List[str]:
    src = VIDEOS_DIR / "sample_normal_crowd.avi"
    if not src.exists():
        return []
    bg, sprites = _extract_person_sprites(src)
    if not sprites:
        return []

    created: List[str] = []
    fps = 12.0
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")

    # 1. Counter-flow video (6 people walking right, 4 people walking left in same ROI)
    p_cf = VIDEOS_DIR / "test_counterflow.mp4"
    w_cf = cv2.VideoWriter(str(p_cf), fourcc, fps, (854, 480))
    for f in range(96):  # 8 seconds
        frame = bg.copy()
        for i in range(6):
            sp = sprites[i % len(sprites)]
            x = int(140 + (f * 5.2 + i * 55) % 580)
            y = 180 + (i % 3) * 58
            _paste_sprite(frame, sp, x, y)
        for j in range(4):
            sp = cv2.flip(sprites[(j + 2) % len(sprites)], 1)
            x = int(710 - (f * 5.4 + j * 65) % 560)
            y = 205 + (j % 2) * 65
            _paste_sprite(frame, sp, x, y)
        w_cf.write(frame)
    w_cf.release()
    created.append(p_cf.name)

    # 2. Sudden surge video (normal walk 38 px/s for 3.5s, then sudden 3.5x speed surge)
    p_sg = VIDEOS_DIR / "test_sudden_surge.mp4"
    w_sg = cv2.VideoWriter(str(p_sg), fourcc, fps, (854, 480))
    xs = [160.0 + i * 55.0 for i in range(6)]
    for f in range(96):
        frame = bg.copy()
        step = 3.4 if f < 42 else 12.0
        for i in range(6):
            xs[i] = 100.0 + ((xs[i] + step - 100.0) % 660.0)
            _paste_sprite(frame, sprites[i % len(sprites)], int(xs[i]), 190 + (i % 3) * 55)
        w_sg.write(frame)
    w_sg.release()
    created.append(p_sg.name)

    # 3. Bottleneck video (8 people densely stalled inside central ROI)
    p_bn = VIDEOS_DIR / "test_bottleneck.mp4"
    w_bn = cv2.VideoWriter(str(p_bn), fourcc, fps, (854, 480))
    for f in range(96):
        frame = bg.copy()
        for i in range(8):
            sp = sprites[i % len(sprites)]
            row, col = divmod(i, 4)
            cx = 310 + col * 62 + int(2.0 * np.sin(f * 0.25 + i))
            cy = 200 + row * 85 + int(2.0 * np.cos(f * 0.25 + i))
            _paste_sprite(frame, sp, cx, cy)
        w_bn.write(frame)
    w_bn.release()
    created.append(p_bn.name)

    # 4. Night-time / low-visibility footage
    p_nv = VIDEOS_DIR / "test_low_visibility_night.mp4"
    w_nv = cv2.VideoWriter(str(p_nv), fourcc, fps, (854, 480))
    for f in range(60):
        frame = bg.copy()
        for i in range(4):
            _paste_sprite(frame, sprites[i % len(sprites)], int(180 + (f * 4 + i * 80) % 500), 220 + (i % 2) * 50)
        dark = (frame.astype(np.float32) * 0.08).astype(np.uint8)
        dark = cv2.GaussianBlur(dark, (21, 21), 0)
        w_nv.write(dark)
    w_nv.release()
    created.append(p_nv.name)

    return created


if __name__ == "__main__":
    out = generate_all()
    print("Generated scenario videos:", out)
