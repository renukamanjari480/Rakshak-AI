"""Real people counting, configurable entry/exit line crossings, queue length, and occupancy estimates."""

from __future__ import annotations

from typing import Any, Dict, List, Set, Tuple


def _signed_side(pt: Tuple[float, float], p1: Tuple[float, float], p2: Tuple[float, float]) -> float:
    return (p2[0] - p1[0]) * (pt[1] - p1[1]) - (p2[1] - p1[1]) * (pt[0] - p1[0])


class PeopleCounter:
    """Tracks people counts, unique line crossings (in/out), queue lengths, and occupancy."""

    def __init__(self) -> None:
        self.prev_side: Dict[int, float] = {}
        self.counted_in: Set[int] = set()
        self.counted_out: Set[int] = set()
        self.inflow_total: int = 0
        self.outflow_total: int = 0

    def reset(self) -> None:
        self.prev_side.clear()
        self.counted_in.clear()
        self.counted_out.clear()
        self.inflow_total = 0
        self.outflow_total = 0

    def update(
        self,
        tracked_objects: List[Dict[str, Any]],
        frame_shape: Tuple[int, int, int],
        counting_line: Dict[str, Any],
        operational_threshold: int = 80,
        estimated_capacity: int = 100,
    ) -> Dict[str, Any]:
        h, w = frame_shape[:2]
        p1_norm = counting_line.get("p1", [0.15, 0.52])
        p2_norm = counting_line.get("p2", [0.85, 0.52])
        in_dir = counting_line.get("in_direction", [0, 1])

        p1 = (p1_norm[0] * w, p1_norm[1] * h)
        p2 = (p2_norm[0] * w, p2_norm[1] * h)

        # Normal vector pointing along line cross-product side > 0
        # Line tangent T = (p2 - p1); side > 0 corresponds to (Tx*dy - Ty*dx) > 0
        tx = p2[0] - p1[0]
        ty = p2[1] - p1[1]
        in_side_sign = 1.0 if (tx * in_dir[1] - ty * in_dir[0]) >= 0 else -1.0

        roi_count = 0
        queue_count = 0

        for obj in tracked_objects:
            tid = int(obj["track_id"])
            fx, fy = obj.get("footpoint", obj.get("center", (0.0, 0.0)))
            if obj.get("in_roi", True):
                roi_count += 1
                if float(obj.get("speed_px_sec", 0.0)) < 22.0:
                    queue_count += 1

            side = _signed_side((fx, fy), p1, p2)
            # Deadzone around the line to prevent jitter double-counting
            if abs(side) < 120.0:
                continue

            if tid in self.prev_side:
                prev = self.prev_side[tid]
                if prev * side < 0:
                    # Crossed the line!
                    crossed_to_in = (side * in_side_sign) > 0
                    if crossed_to_in and tid not in self.counted_in:
                        self.inflow_total += 1
                        self.counted_in.add(tid)
                        self.counted_out.discard(tid)
                    elif (not crossed_to_in) and tid not in self.counted_out:
                        self.outflow_total += 1
                        self.counted_out.add(tid)
                        self.counted_in.discard(tid)
            self.prev_side[tid] = side

        current_count = len(tracked_objects)
        net_accumulation = self.inflow_total - self.outflow_total
        occ_vs_threshold = (current_count / max(operational_threshold, 1)) * 100.0
        occ_vs_capacity = (current_count / max(estimated_capacity, 1)) * 100.0

        return {
            "current_count": current_count,
            "roi_count": roi_count,
            "inflow": self.inflow_total,
            "outflow": self.outflow_total,
            "net_accumulation": net_accumulation,
            "queue_length": queue_count,
            "occupancy_threshold_pct": round(occ_vs_threshold, 1),
            "occupancy_capacity_pct": round(occ_vs_capacity, 1),
            "operational_threshold": operational_threshold,
            "estimated_capacity": estimated_capacity,
        }
