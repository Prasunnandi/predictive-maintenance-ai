"""Automated unit and API tests for Predictive Maintenance AI FastAPI backend."""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.main import ASSET_DATABASE, app  # noqa: E402
from app.prognostics import analyze_fft_waveform, compute_rul_prediction  # noqa: E402


class PredictiveMaintenanceApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def test_health_and_summary(self) -> None:
        res = self.client.get("/health")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["status"], "healthy")

        summary = self.client.get("/api/v1/telemetry/summary")
        self.assertEqual(summary.status_code, 200)
        body = summary.json()
        self.assertEqual(body["total_monitored_assets"], len(ASSET_DATABASE))
        self.assertEqual(body["critical_alerts_count"], 2)
        self.assertEqual(body["warning_degraded_count"], 1)
        self.assertEqual(body["healthy_nominal_count"], 2)

    def test_assets_list_and_detail_lookup(self) -> None:
        list_res = self.client.get("/api/v1/assets")
        self.assertEqual(list_res.status_code, 200)
        self.assertEqual(len(list_res.json()), 5)

        detail_res = self.client.get("/api/v1/assets/asset-turbine-04")
        self.assertEqual(detail_res.status_code, 200)
        self.assertEqual(detail_res.json()["asset_id"], "ASSET-TURBINE-04")

        missing_res = self.client.get("/api/v1/assets/ASSET-UNKNOWN-99")
        self.assertEqual(missing_res.status_code, 404)

    def test_calibrated_turbine_prediction_avoids_false_critical(self) -> None:
        turbine = next(a for a in ASSET_DATABASE if a["asset_id"] == "ASSET-TURBINE-04")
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
        pred = res.json()
        self.assertEqual(pred["asset_class_applied"], "gas_turbine")
        self.assertEqual(pred["maintenance_status"], "DEGRADED_WARNING")
        self.assertEqual(pred["primary_anomalous_feature"], "temperature_c")
        self.assertLessEqual(pred["p10_rul_hours"], pred["estimated_rul_hours"])
        self.assertLessEqual(pred["estimated_rul_hours"], pred["p90_rul_hours"])

    def test_healthy_assets_report_none_anomalous_feature(self) -> None:
        for asset_id in ("ASSET-PUMP-209", "ASSET-MOTOR-55"):
            asset = next(a for a in ASSET_DATABASE if a["asset_id"] == asset_id)
            res = self.client.post(
                "/api/v1/predict",
                json={
                    "temperature_c": asset["temperature_c"],
                    "vibration_rms_g": asset["vibration_rms_g"],
                    "bearing_pressure_bar": asset["bearing_pressure_bar"],
                    "acoustic_emission_db": asset["acoustic_emission_db"],
                    "oil_contamination_ppm": asset["oil_contamination_ppm"],
                    "asset_type": asset["asset_type"],
                },
            )
            self.assertEqual(res.status_code, 200)
            pred = res.json()
            self.assertEqual(pred["maintenance_status"], "HEALTHY_NOMINAL")
            self.assertEqual(pred["primary_anomalous_feature"], "none")
            self.assertEqual(pred["contributing_factors"], [])

    def test_oil_pressure_starvation_is_detected(self) -> None:
        res = self.client.post(
            "/api/v1/predict",
            json={
                "temperature_c": 65.0,
                "vibration_rms_g": 1.4,
                "bearing_pressure_bar": 2.0,
                "acoustic_emission_db": 48.0,
                "oil_contamination_ppm": 12.0,
                "asset_type": "High-Pressure Hydraulic Feed Pump",
            },
        )
        self.assertEqual(res.status_code, 200)
        pred = res.json()
        self.assertTrue(pred["pressure_starvation_detected"])
        self.assertEqual(pred["primary_anomalous_feature"], "bearing_pressure_bar")
        self.assertGreater(pred["failure_probability_pct"], 50.0)
        self.assertNotEqual(pred["maintenance_status"], "HEALTHY_NOMINAL")

    def test_smooth_monotonic_rul_without_threshold_cliffs(self) -> None:
        low = compute_rul_prediction(
            temperature_c=60.0,
            vibration_rms_g=2.5,
            bearing_pressure_bar=15.0,
            acoustic_emission_db=52.0,
            oil_contamination_ppm=15.0,
        )
        slightly_higher = compute_rul_prediction(
            temperature_c=62.0,
            vibration_rms_g=2.7,
            bearing_pressure_bar=15.0,
            acoustic_emission_db=54.0,
            oil_contamination_ppm=16.0,
        )
        self.assertGreaterEqual(low["estimated_rul_hours"], slightly_higher["estimated_rul_hours"])
        ratio = low["estimated_rul_hours"] / max(1, slightly_higher["estimated_rul_hours"])
        self.assertLess(ratio, 1.5)

    def test_invalid_negative_sensor_rejected(self) -> None:
        res = self.client.post(
            "/api/v1/predict",
            json={
                "temperature_c": 60.0,
                "vibration_rms_g": -2.0,
                "bearing_pressure_bar": 15.0,
                "acoustic_emission_db": 45.0,
                "oil_contamination_ppm": 10.0,
            },
        )
        self.assertEqual(res.status_code, 422)

    def test_cmapss_dataset_endpoint(self) -> None:
        res = self.client.get("/api/v1/datasets/cmapss?unit_number=1&limit=10")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["totalEngines"], 5)
        self.assertEqual(body["returnedRecords"], 10)
        self.assertEqual(body["records"][-1]["remainingUsefulLifeCycles"], 0)

        missing = self.client.get("/api/v1/datasets/cmapss?unit_number=99")
        self.assertEqual(missing.status_code, 404)

    def test_fft_signal_endpoint_and_bpfo_detection(self) -> None:
        sample_rate = 2048.0
        n = 512
        bpfo_hz = 107.36  # 6205 bearing at 1800 RPM
        signal = [
            1.5 * math.sin(2.0 * math.pi * 30.0 * (i / sample_rate))
            + 4.0 * math.sin(2.0 * math.pi * bpfo_hz * (i / sample_rate))
            for i in range(n)
        ]
        res = self.client.post(
            "/api/v1/signals/fft",
            json={
                "signal": signal,
                "sample_rate_hz": sample_rate,
                "rpm": 1800.0,
                "amplitude_alarm_threshold": 2.5,
            },
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["severity"], "CRITICAL")
        anomaly_types = {a["type"] for a in body["anomalies"]}
        self.assertIn("BPFO_BALL_PASS_OUTER_RACE", anomaly_types)

        short_res = self.client.post("/api/v1/signals/fft", json={"signal": [0.1] * 16})
        self.assertEqual(short_res.status_code, 422)

        with self.assertRaises(ValueError):
            analyze_fft_waveform([0.0] * 32)


if __name__ == "__main__":
    unittest.main(verbosity=2)
