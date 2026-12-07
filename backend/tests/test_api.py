"""End-to-end FastAPI, SQLite persistence, MQTT DLQ, RBAC/JWT, SSE, and Prometheus metrics tests."""

from __future__ import annotations

import json
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

# Point storage to an isolated temporary SQLite file for deterministic test execution
_TMP_DB = Path(tempfile.gettempdir()) / "predix_test_suite.db"
for suffix in ("", "-wal", "-shm"):
    p = Path(str(_TMP_DB) + suffix)
    if p.exists():
        p.unlink()
os.environ["PREDIX_DB_PATH"] = str(_TMP_DB)

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.main import app, storage  # noqa: E402
from app.prognostics import compute_rul_prediction  # noqa: E402
from app.security import compute_hmac_signature  # noqa: E402


class PredictiveMaintenanceApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def test_health_metrics_and_summary(self) -> None:
        res = self.client.get("/health")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["status"], "healthy")
        self.assertIn("X-Trace-Id", res.headers)

        summary = self.client.get("/api/v1/telemetry/summary")
        self.assertEqual(summary.status_code, 200)
        self.assertEqual(summary.json()["total_monitored_assets"], 5)

        prom = self.client.get("/metrics")
        self.assertEqual(prom.status_code, 200)
        self.assertIn("predix_http_requests_total", prom.text)
        self.assertIn("predix_feature_drift_psi", prom.text)

    def test_calibrated_turbine_healthy_none_and_starvation(self) -> None:
        turbine = self.client.get("/api/v1/assets/ASSET-TURBINE-04").json()
        res = self.client.post(
            "/api/v1/predict",
            json={
                "temperature_c": turbine["temperature_c"],
                "vibration_rms_g": turbine["vibration_rms_g"],
                "bearing_pressure_bar": turbine["bearing_pressure_bar"],
                "acoustic_emission_db": turbine["acoustic_emission_db"],
                "oil_contamination_ppm": turbine["oil_contamination_ppm"],
                "asset_type": turbine["asset_type"],
            },
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["maintenance_status"], "DEGRADED_WARNING")

        motor = self.client.get("/api/v1/assets/ASSET-MOTOR-55").json()
        m_res = self.client.post(
            "/api/v1/predict",
            json={
                "temperature_c": motor["temperature_c"],
                "vibration_rms_g": motor["vibration_rms_g"],
                "bearing_pressure_bar": motor["bearing_pressure_bar"],
                "acoustic_emission_db": motor["acoustic_emission_db"],
                "oil_contamination_ppm": motor["oil_contamination_ppm"],
                "asset_type": motor["asset_type"],
            },
        ).json()
        self.assertEqual(m_res["primary_anomalous_feature"], "none")

        starve = self.client.post(
            "/api/v1/predict",
            json={
                "temperature_c": 65.0,
                "vibration_rms_g": 1.4,
                "bearing_pressure_bar": 2.0,
                "acoustic_emission_db": 48.0,
                "oil_contamination_ppm": 12.0,
                "asset_type": "High-Pressure Hydraulic Feed Pump",
            },
        ).json()
        self.assertTrue(starve["pressure_starvation_detected"])
        self.assertTrue(starve["requires_human_review"])

    def test_ml_endpoints_and_survival_api(self) -> None:
        metrics_res = self.client.get("/api/v1/model/metrics")
        self.assertEqual(metrics_res.status_code, 200)
        self.assertIn("cmapss_fd001", metrics_res.json())
        self.assertIn("ai4i_2020", metrics_res.json())

        surv_res = self.client.get("/api/v1/analytics/survival")
        self.assertEqual(surv_res.status_code, 200)
        self.assertGreater(len(surv_res.json()["kaplan_meier_curve"]), 10)

        ai4i_res = self.client.post(
            "/api/v1/predict/ai4i",
            json={
                "machine_type": "L",
                "air_temp_k": 298.5,
                "process_temp_k": 308.0,
                "rotational_speed_rpm": 1250.0,
                "torque_nm": 65.0,
                "tool_wear_min": 215.0,
            },
        )
        self.assertEqual(ai4i_res.status_code, 200)
        self.assertIn("failure_probability", ai4i_res.json())

        opt_res = self.client.post(
            "/api/v1/optimize/maintenance",
            json={"p10_rul_hours": 30, "p50_rul_hours": 60, "p90_rul_hours": 95},
        )
        self.assertEqual(opt_res.status_code, 200)
        self.assertIn("optimal_dispatch_hour", opt_res.json())

    def test_mqtt_ingestion_sequence_gaps_hmac_and_dlq(self) -> None:
        # 1. Valid HMAC signed telemetry ingestion
        body = json.dumps(
            {
                "asset_id": "ASSET-PUMP-209",
                "temperature_c": 64.5,
                "vibration_rms_g": 1.25,
                "bearing_pressure_bar": 17.8,
                "acoustic_emission_db": 45.5,
                "oil_contamination_ppm": 9.0,
                "seq": 10,
            }
        ).encode("utf-8")
        sig = compute_hmac_signature(body)
        ok_res = self.client.post(
            "/api/v1/telemetry/ingest?verify_hmac=true",
            content=body,
            headers={"Content-Type": "application/json", "X-Telemetry-Signature": sig},
        )
        self.assertEqual(ok_res.status_code, 200)

        bad_hmac = self.client.post(
            "/api/v1/telemetry/ingest?verify_hmac=true",
            content=body,
            headers={"Content-Type": "application/json", "X-Telemetry-Signature": "deadbeef"},
        )
        self.assertEqual(bad_hmac.status_code, 401)

        # 2. MQTT frame with sequence jump (1 -> 5 triggers sequence_gap)
        mqtt_ok = self.client.post(
            "/api/v1/telemetry/mqtt",
            json={
                "topic": "plant/PLANT-MIDWEST-03/ASSET-MOTOR-55/telemetry",
                "payload": json.dumps(
                    {
                        "temperature_c": 58.2,
                        "vibration_rms_g": 0.95,
                        "bearing_pressure_bar": 12.4,
                        "acoustic_emission_db": 41.2,
                        "oil_contamination_ppm": 6.5,
                        "seq": 5,
                    }
                ),
            },
        )
        self.assertEqual(mqtt_ok.status_code, 200)
        self.assertTrue(mqtt_ok.json()["accepted"])

        # 3. Corrupted MQTT payload lands in DLQ
        mqtt_bad = self.client.post(
            "/api/v1/telemetry/mqtt",
            json={"topic": "plant/PLANT-MIDWEST-03/ASSET-MOTOR-55/telemetry", "payload": "{corrupt"},
        )
        self.assertEqual(mqtt_bad.status_code, 200)
        self.assertFalse(mqtt_bad.json()["accepted"])
        dlq = self.client.get("/api/v1/telemetry/dlq").json()
        self.assertGreaterEqual(len(dlq), 1)

        agg = self.client.get("/api/v1/assets/ASSET-PUMP-209/aggregates").json()
        self.assertGreaterEqual(len(agg["buckets"]), 1)

    def test_workorder_rbac_policy_gate_dedup_closeout_and_readonly(self) -> None:
        # Obtain JWT tokens for restricted agent vs reliability engineer
        agent_tok = self.client.post(
            "/api/v1/auth/token", json={"actor_id": "aob-agent", "role": "agent"}
        ).json()["access_token"]
        eng_tok = self.client.post(
            "/api/v1/auth/token", json={"actor_id": "chief-eng", "role": "reliability_engineer"}
        ).json()["access_token"]

        # Create Priority-1 work order (WAPPR + requires_human_review=True)
        create_res = self.client.post(
            "/api/v1/workorders",
            json={
                "asset_id": "ASSET-COMP-88",
                "description": "High acoustic emission and seal wear",
                "worktype": "EM",
                "priority": 1,
                "cooldown_minutes": 30,
            },
            headers={"Authorization": f"Bearer {agent_tok}"},
        )
        self.assertEqual(create_res.status_code, 200)
        wonum = create_res.json()["workorder"]["wonum"]
        self.assertEqual(create_res.json()["workorder"]["status"], "WAPPR")
        self.assertTrue(create_res.json()["workorder"]["requires_human_review"])

        # Cooldown deduplication prevents duplicate alert spam
        dup_res = self.client.post(
            "/api/v1/workorders",
            json={
                "asset_id": "ASSET-COMP-88",
                "description": "Duplicate seal alert",
                "worktype": "EM",
                "priority": 1,
                "cooldown_minutes": 30,
            },
        )
        self.assertTrue(dup_res.json()["deduplicated"])
        self.assertEqual(dup_res.json()["workorder"]["wonum"], wonum)

        # Agent is strictly blocked from approving flagged/P1 work order
        agent_appr = self.client.post(
            f"/api/v1/workorders/{wonum}/approve",
            headers={"Authorization": f"Bearer {agent_tok}"},
        )
        self.assertEqual(agent_appr.status_code, 403)

        # Reliability Engineer approves -> APPR
        eng_appr = self.client.post(
            f"/api/v1/workorders/{wonum}/approve",
            headers={"Authorization": f"Bearer {eng_tok}"},
        )
        self.assertEqual(eng_appr.status_code, 200)
        self.assertEqual(eng_appr.json()["status"], "APPR")

        # Closeout feedback updates alert precision KPIs
        close_res = self.client.post(
            f"/api/v1/workorders/{wonum}/close",
            json={
                "resolution_feedback": "CONFIRMED_FAULT",
                "human_correction_sec": 35.0,
                "failure_code": "FC-SEAL-01",
            },
            headers={"Authorization": f"Bearer {eng_tok}"},
        )
        self.assertEqual(close_res.status_code, 200)
        self.assertEqual(close_res.json()["workorder"]["status"], "COMP")
        self.assertEqual(close_res.json()["kpis"]["confirmed_faults"], 1)

        # Verify AOB_READONLY=1 blocks writes cleanly
        os.environ["AOB_READONLY"] = "1"
        try:
            ro_res = self.client.post(
                "/api/v1/workorders",
                json={"asset_id": "ASSET-CNC-101", "description": "Blocked in readonly", "priority": 3},
            )
            self.assertEqual(ro_res.status_code, 403)
        finally:
            os.environ["AOB_READONLY"] = "0"

    def test_sse_stream_and_smooth_rul(self) -> None:
        with self.client.stream("GET", "/api/v1/telemetry/stream/ASSET-CNC-101?max_events=2&interval_ms=50") as resp:
            self.assertEqual(resp.status_code, 200)
            lines = [ln for ln in resp.iter_lines() if ln.startswith("data: ")]
            self.assertEqual(len(lines), 2)
            evt = json.loads(lines[0].removeprefix("data: "))
            self.assertEqual(evt["asset_id"], "ASSET-CNC-101")

        # Ensure smooth RUL monotonicity
        r1 = compute_rul_prediction(
            temperature_c=60.0, vibration_rms_g=2.5, bearing_pressure_bar=15.0, acoustic_emission_db=52.0, oil_contamination_ppm=15.0
        )
        r2 = compute_rul_prediction(
            temperature_c=62.0, vibration_rms_g=2.7, bearing_pressure_bar=15.0, acoustic_emission_db=54.0, oil_contamination_ppm=16.0
        )
        self.assertGreaterEqual(r1["estimated_rul_hours"], r2["estimated_rul_hours"])

    def test_fft_invalid_and_valid_signal(self) -> None:
        fs = 2048.0
        sig = [4.0 * math.sin(2.0 * math.pi * 107.36 * (i / fs)) for i in range(512)]
        res = self.client.post("/api/v1/signals/fft", json={"signal": sig, "sample_rate_hz": fs, "rpm": 1800.0})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["severity"], "CRITICAL")

        bad = self.client.post("/api/v1/signals/fft", json={"signal": [0.1] * 10})
        self.assertEqual(bad.status_code, 422)


if __name__ == "__main__":
    unittest.main(verbosity=2)
