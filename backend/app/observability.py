"""Prometheus metrics exposition, OpenTelemetry span tracing, and PSI drift monitoring."""

from __future__ import annotations

import threading
import uuid
from collections import Counter, deque
from typing import Deque, Dict, List

import numpy as np
from opentelemetry import trace

from app.ml_engine import compute_psi

_TRACER = trace.get_tracer("predictive-maintenance-ai")


class ObservabilityManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.requests_total: Counter = Counter()
        self.errors_total: Counter = Counter()
        self.latencies_ms: Deque[float] = deque(maxlen=1000)
        self.predictions_total: Counter = Counter()
        self.dlq_events_total: int = 0
        self.sensor_faults_total: int = 0
        self.live_temperatures: Deque[float] = deque(maxlen=200)
        self.live_vibrations: Deque[float] = deque(maxlen=200)
        # Nominal baseline samples for PSI drift checks
        rng = np.random.default_rng(7)
        self._ref_temp = rng.normal(72.0, 12.0, 200)
        self._ref_vib = rng.normal(1.8, 0.8, 200)

    def start_trace_id(self) -> str:
        with _TRACER.start_as_current_span("api_request"):
            return uuid.uuid4().hex[:16]

    def record_request(self, method: str, path: str, status_code: int, duration_ms: float) -> None:
        with self._lock:
            key = f"{method}:{path}:{status_code}"
            self.requests_total[key] += 1
            if status_code >= 400:
                self.errors_total[status_code] += 1
            self.latencies_ms.append(duration_ms)

    def record_prediction(
        self,
        *,
        status: str,
        temperature_c: float,
        vibration_rms_g: float,
        sensor_fault: bool,
    ) -> None:
        with self._lock:
            self.predictions_total[status] += 1
            self.live_temperatures.append(temperature_c)
            self.live_vibrations.append(vibration_rms_g)
            if sensor_fault:
                self.sensor_faults_total += 1

    def record_dlq(self) -> None:
        with self._lock:
            self.dlq_events_total += 1

    def get_summary(self) -> Dict[str, object]:
        with self._lock:
            lats = sorted(self.latencies_ms)
            p50 = lats[len(lats) // 2] if lats else 0.0
            p95 = lats[int(len(lats) * 0.95)] if lats else 0.0
            p99 = lats[int(len(lats) * 0.99)] if lats else 0.0
            temp_psi = compute_psi(self._ref_temp, np.array(self.live_temperatures, dtype=float))
            vib_psi = compute_psi(self._ref_vib, np.array(self.live_vibrations, dtype=float))
            return {
                "total_requests": sum(self.requests_total.values()),
                "total_errors": sum(self.errors_total.values()),
                "latency_ms": {"p50": round(p50, 2), "p95": round(p95, 2), "p99": round(p99, 2)},
                "predictions_by_status": dict(self.predictions_total),
                "sensor_faults_flagged": self.sensor_faults_total,
                "mqtt_dlq_events": self.dlq_events_total,
                "drift_psi": {"temperature_c": round(temp_psi, 4), "vibration_rms_g": round(vib_psi, 4)},
            }

    def render_prometheus(self) -> str:
        s = self.get_summary()
        lines: List[str] = [
            "# HELP predix_http_requests_total Total HTTP requests handled",
            "# TYPE predix_http_requests_total counter",
            f"predix_http_requests_total {s['total_requests']}",
            "# HELP predix_http_errors_total Total HTTP 4xx/5xx errors",
            "# TYPE predix_http_errors_total counter",
            f"predix_http_errors_total {s['total_errors']}",
            "# HELP predix_request_latency_p95_ms P95 HTTP request latency in milliseconds",
            "# TYPE predix_request_latency_p95_ms gauge",
            f"predix_request_latency_p95_ms {s['latency_ms']['p95']}",
            "# HELP predix_sensor_faults_total Suspected sensor faults isolated",
            "# TYPE predix_sensor_faults_total counter",
            f"predix_sensor_faults_total {s['sensor_faults_flagged']}",
            "# HELP predix_mqtt_dlq_total Corrupted or invalid telemetry packets sent to DLQ",
            "# TYPE predix_mqtt_dlq_total counter",
            f"predix_mqtt_dlq_total {s['mqtt_dlq_events']}",
            "# HELP predix_feature_drift_psi Population Stability Index drift score",
            "# TYPE predix_feature_drift_psi gauge",
            f'predix_feature_drift_psi{{feature="temperature_c"}} {s["drift_psi"]["temperature_c"]}',
            f'predix_feature_drift_psi{{feature="vibration_rms_g"}} {s["drift_psi"]["vibration_rms_g"]}',
        ]
        for st, cnt in s["predictions_by_status"].items():
            lines.append(f'predix_predictions_total{{status="{st}"}} {cnt}')
        return "\n".join(lines) + "\n"
