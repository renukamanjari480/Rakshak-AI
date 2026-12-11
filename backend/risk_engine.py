"""Multi-factor rule-based risk assessment and early-warning engine with explainability."""

from __future__ import annotations

from collections import deque
from typing import Any, Deque, Dict, List, Optional, Tuple

import numpy as np


class RiskEngine:
    """Computes explainable crowd safety risk scores across configurable rolling time windows."""

    def __init__(self, max_history_sec: float = 960.0) -> None:
        self.max_history_sec = max_history_sec
        # (ts_epoch, risk_score, people_count, net_accumulation)
        self.history: Deque[Tuple[float, float, int, int]] = deque()

    def reset(self) -> None:
        self.history.clear()

    def evaluate(
        self,
        ts_epoch: float,
        people_metrics: Dict[str, Any],
        movement_metrics: Dict[str, Any],
        counterflow_metrics: Dict[str, Any],
        surge_metrics: Dict[str, Any],
        bottleneck_metrics: Dict[str, Any],
        behaviour_metrics: Dict[str, Any],
        quality_metrics: Dict[str, Any],
        sensor_readings: List[Dict[str, Any]],
        thresholds: Dict[str, Any],
        window_sec: float = 60.0,
    ) -> Dict[str, Any]:
        occ_pct = float(people_metrics.get("occupancy_threshold_pct", 0.0))
        occ_warn = float(thresholds.get("occupancy_warning_pct", 65.0))
        occ_crit = float(thresholds.get("occupancy_critical_pct", 85.0))

        cf_status = counterflow_metrics.get("status", "NORMAL")
        cf_pct = float(counterflow_metrics.get("opposing_pct", 0.0))

        surge_status = surge_metrics.get("status", "NORMAL")
        surge_ratio = float(surge_metrics.get("speed_ratio", 1.0))

        bn_status = bottleneck_metrics.get("status", "NORMAL")
        bn_score = float(bottleneck_metrics.get("bottleneck_score", 0.0))
        bn_dur = float(bottleneck_metrics.get("congestion_duration_sec", 0.0))

        beh_score = float(behaviour_metrics.get("behaviour_score", 0.0))

        # Check environmental sensors in same ghat (e.g., high AQI/temp)
        env_contrib = 0.0
        env_reasons: List[str] = []
        for sr in sensor_readings:
            if sr.get("health") == "NOT_RESPONDING":
                continue  # Missing sensor data is NOT a crowd emergency
            val = sr.get("value")
            emax = sr.get("expected_max")
            if val is not None and emax is not None and float(val) > float(emax):
                env_contrib = max(env_contrib, 8.0)
                env_reasons.append(f"{sr.get('sensor_id')} above expected max ({val} {sr.get('unit')})")

        # Weighted transparent scoring (0..100)
        contributions: List[Dict[str, Any]] = []

        density_pts = min((occ_pct / max(occ_crit, 1.0)) * 24.0, 26.0)
        if density_pts >= 8.0:
            contributions.append({"indicator": "Crowd Occupancy", "points": round(density_pts, 1), "detail": f"{occ_pct:.1f}% of operational threshold"})

        cf_pts = 0.0
        if cf_status == "CRITICAL":
            cf_pts = 26.0
        elif cf_status == "WARNING":
            cf_pts = 16.0
        elif cf_pct >= 12.0:
            cf_pts = 6.0
        if cf_pts > 0:
            contributions.append({"indicator": "Counter-Flow", "points": cf_pts, "detail": f"{cf_pct:.1f}% opposing flow ({cf_status})"})

        surge_pts = 0.0
        if surge_status == "CRITICAL":
            surge_pts = 26.0
        elif surge_status == "WARNING":
            surge_pts = 16.0
        elif surge_ratio >= 1.35 and int(surge_metrics.get("people_involved", 0)) >= 3:
            surge_pts = 6.0
        if surge_pts > 0:
            contributions.append({"indicator": "Crowd Surge", "points": surge_pts, "detail": f"{surge_ratio:.2f}x baseline speed ({surge_status})"})

        bn_pts = 0.0
        if bn_status == "CRITICAL":
            bn_pts = 26.0
        elif bn_status == "WARNING":
            bn_pts = 16.0
        elif bn_score >= 45.0:
            bn_pts = round(bn_score * 0.16, 1)
        if bn_pts > 0:
            contributions.append({"indicator": "Bottleneck Congestion", "points": bn_pts, "detail": f"Score {bn_score:.0f}/100 for {bn_dur:.1f}s ({bn_status})"})

        beh_pts = round(min(beh_score * 0.22, 20.0), 1)
        if beh_pts >= 6.0:
            contributions.append({"indicator": "Behaviour Indicators", "points": beh_pts, "detail": f"{len(behaviour_metrics.get('indicators', []))} indicator(s) awaiting verification"})

        if env_contrib > 0:
            contributions.append({"indicator": "Environmental Sensor", "points": env_contrib, "detail": "; ".join(env_reasons)})

        # Accumulation trend over selected window
        since = ts_epoch - window_sec
        win_items = [item for item in self.history if item[0] >= since]
        acc_pts = 0.0
        if len(win_items) >= 4:
            acc_delta = people_metrics.get("net_accumulation", 0) - win_items[0][3]
            if acc_delta >= 8:
                acc_pts = min(acc_delta * 0.6, 10.0)
                contributions.append({"indicator": "Net Accumulation Rate", "points": round(acc_pts, 1), "detail": f"+{acc_delta} net entries in window"})

        raw_score = density_pts + cf_pts + surge_pts + bn_pts + beh_pts + env_contrib + acc_pts
        risk_score = round(float(np.clip(raw_score, 0.0, 100.0)), 1)

        # Severe condition check (never escalate poor visibility into crowd emergency!)
        q_label = quality_metrics.get("quality_label", "GOOD")
        severe_count = sum(1 for s in (cf_status, surge_status, bn_status) if s == "CRITICAL")
        warn_count = sum(1 for s in (cf_status, surge_status, bn_status) if s == "WARNING")

        if severe_count >= 1 or risk_score >= 65.0 or occ_pct >= occ_crit:
            risk_level = "CRITICAL"
        elif warn_count >= 1 or risk_score >= 34.0 or occ_pct >= occ_warn:
            risk_level = "WARNING"
        else:
            risk_level = "NORMAL"

        # Record history and compute trend
        self.history.append((ts_epoch, risk_score, int(people_metrics.get("current_count", 0)), int(people_metrics.get("net_accumulation", 0))))
        cutoff = ts_epoch - self.max_history_sec
        while self.history and self.history[0][0] < cutoff:
            self.history.popleft()

        trend = "STABLE"
        if len(win_items) >= 6:
            mid = len(win_items) // 2
            prev_mean = float(np.mean([x[1] for x in win_items[:mid]]))
            curr_mean = float(np.mean([x[1] for x in win_items[mid:]]))
            if curr_mean - prev_mean >= 6.0:
                trend = "INCREASING"
            elif prev_mean - curr_mean >= 6.0:
                trend = "DECREASING"

        # Probability of risk (0..99%) combining score, trend velocity, and occupancy pressure
        trend_delta = 6.0 if trend == "INCREASING" else (-5.0 if trend == "DECREASING" else 0.0)
        prob_raw = 0.68 * risk_score + 0.24 * min(occ_pct, 100.0) + trend_delta
        if severe_count >= 1:
            prob_raw = max(prob_raw, 78.0)
        elif warn_count >= 1:
            prob_raw = max(prob_raw, 48.0)
        risk_probability_pct = round(float(np.clip(prob_raw, 2.0, 99.0)), 1)

        prior_notification = risk_level in ("WARNING", "CRITICAL") or risk_probability_pct >= 50.0
        siren_recommended = risk_level == "CRITICAL" or risk_probability_pct >= 75.0 or occ_pct >= occ_crit

        # Data quality & confidence
        confidence = 0.90
        if q_label == "DEGRADED":
            confidence = 0.64
        elif q_label == "POOR":
            confidence = 0.32

        if risk_level == "NORMAL":
            explanation = "Crowd movement speed, density, and flow direction are within configured operational limits."
            suggested_action = "Continue standard monitoring."
        elif risk_level == "WARNING":
            top = ", ".join(c["indicator"] for c in sorted(contributions, key=lambda x: -x["points"])[:2]) or "Elevated metrics"
            explanation = f"Warning assigned due to: {top}. Prior police/steward readiness notice advised."
            suggested_action = "Verify live camera feed, throttle incoming entry if occupancy rises, and send prior notice to Police Crowd Management."
        else:
            top = ", ".join(c["indicator"] for c in sorted(contributions, key=lambda x: -x["points"])[:3]) or "Critical threshold crossed"
            explanation = f"Critical risk assigned due to severe/persistent indicators: {top}."
            suggested_action = "STOP incoming crowd entry at upstream gates, open relief exits, sound control-room siren, and transfer command to Police Crowd Management."

        return {
            "model_type": "Explainable Rule-Based Multi-Indicator Engine (non-predictive advisory)",
            "window_sec": window_sec,
            "risk_score": risk_score,
            "risk_probability_pct": risk_probability_pct,
            "risk_level": risk_level,
            "trend": trend,
            "prior_notification": prior_notification,
            "siren_recommended": siren_recommended,
            "contributing_indicators": sorted(contributions, key=lambda x: -x["points"]),
            "explanation": explanation,
            "data_quality": q_label,
            "confidence": round(confidence, 2),
            "suggested_action": suggested_action,
        }
