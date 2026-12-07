"""Rigorous ML & DSP evaluation tests against real downloaded web benchmarks (C-MAPSS FD001/FD002, AI4I 2020, NASA IMS)."""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.ml_engine import (  # noqa: E402
    CMAPSS_CORE_SENSORS,
    get_ai4i_artifact,
    get_cmapss_artifact,
    get_fd002_regime_artifact,
    load_ims_bearing_summary,
    locate_data_dir,
    normalize_by_operating_regime,
    optimize_maintenance_window,
    predict_ai4i_failure,
    predict_cmapss_engine,
)
from app.prognostics import analyze_fft_waveform, compute_rul_prediction  # noqa: E402


class RealBenchmarkValidationTests(unittest.TestCase):
    def test_cmapss_fd001_groupkfold_and_heldout_conformal_evaluation(self) -> None:
        art = get_cmapss_artifact()
        m = art.metrics
        print("\n[C-MAPSS FD001 Metrics]", m)
        self.assertEqual(m["train_engines"], 100)
        self.assertEqual(m["train_rows"], 20631)
        self.assertEqual(m["test_engines"], 100)
        self.assertLess(m["test_rmse"], 22.0)
        self.assertLess(m["test_mae"], 18.0)
        self.assertGreaterEqual(m["conformal_coverage_pct"], 70.0)
        self.assertGreater(len(art.feature_importances), 0)
        self.assertGreater(len(art.survival_curve), 20)

        # Verify prediction on an actual held-out FD001 test engine trajectory
        data_dir = locate_data_dir()
        test_df = pd.read_csv(
            data_dir / "benchmarks" / "test_FD001.txt",
            sep=r"\s+",
            header=None,
            names=["unit_number", "cycle", "op_setting_1", "op_setting_2", "op_setting_3"]
            + [f"s_{i}" for i in range(1, 22)],
        )
        unit1 = test_df[test_df["unit_number"] == 1].tail(5)
        hist = [row[CMAPSS_CORE_SENSORS].to_dict() for _, row in unit1.iterrows()]
        last_row = unit1.iloc[-1]
        pred = predict_cmapss_engine(
            cycle=int(last_row["cycle"]),
            sensors=last_row[CMAPSS_CORE_SENSORS].to_dict(),
            recent_history=hist,
        )
        print("[C-MAPSS Test Unit 1 Pred]", pred)
        self.assertLessEqual(pred["p10_rul_cycles"], pred["predicted_rul_cycles"])
        self.assertLessEqual(pred["predicted_rul_cycles"], pred["p90_rul_cycles"])

    def test_cmapss_fd002_operating_regime_clustering(self) -> None:
        fd002 = get_fd002_regime_artifact()
        print(f"\n[C-MAPSS FD002 Regimes] rows={fd002.train_rows}, clusters={fd002.n_regimes}")
        self.assertEqual(fd002.train_rows, 53759)
        self.assertEqual(fd002.n_regimes, 6)

        # Distinct flight altitudes (sea-level vs 42k ft cruise) must map to different operating regimes
        data_dir = locate_data_dir()
        df2 = pd.read_csv(
            data_dir / "benchmarks" / "train_FD002.txt",
            sep=r"\s+",
            header=None,
            nrows=500,
        )
        low_alt = df2[df2[2] < 5.0].iloc[0]
        high_alt = df2[df2[2] > 35.0].iloc[0]
        r_low = normalize_by_operating_regime(
            (float(low_alt[2]), float(low_alt[3]), float(low_alt[4])),
            {f"s_{i}": float(low_alt[4 + i]) for i in range(1, 22) if f"s_{i}" in CMAPSS_CORE_SENSORS},
        )
        r_high = normalize_by_operating_regime(
            (float(high_alt[2]), float(high_alt[3]), float(high_alt[4])),
            {f"s_{i}": float(high_alt[4 + i]) for i in range(1, 22) if f"s_{i}" in CMAPSS_CORE_SENSORS},
        )
        self.assertNotEqual(r_low["regime_id"], r_high["regime_id"])

    def test_uci_ai4i_2020_failure_classification(self) -> None:
        ai4i = get_ai4i_artifact()
        print("\n[UCI AI4I 2020 Metrics]", ai4i.metrics)
        self.assertEqual(ai4i.metrics["rows"], 10000)
        self.assertGreater(ai4i.metrics["cv_roc_auc"], 0.90)

        # Test against actual failing and healthy rows from ai4i2020.csv
        data_dir = locate_data_dir()
        df = pd.read_csv(data_dir / "benchmarks" / "ai4i2020.csv")
        fail_row = df[df["Machine failure"] == 1].iloc[0]
        healthy_row = df[df["Machine failure"] == 0].iloc[0]

        fail_pred = predict_ai4i_failure(
            machine_type=str(fail_row["Type"]),
            air_temp_k=float(fail_row["Air temperature [K]"]),
            process_temp_k=float(fail_row["Process temperature [K]"]),
            rotational_speed_rpm=float(fail_row["Rotational speed [rpm]"]),
            torque_nm=float(fail_row["Torque [Nm]"]),
            tool_wear_min=float(fail_row["Tool wear [min]"]),
        )
        ok_pred = predict_ai4i_failure(
            machine_type=str(healthy_row["Type"]),
            air_temp_k=float(healthy_row["Air temperature [K]"]),
            process_temp_k=float(healthy_row["Process temperature [K]"]),
            rotational_speed_rpm=float(healthy_row["Rotational speed [rpm]"]),
            torque_nm=float(healthy_row["Torque [Nm]"]),
            tool_wear_min=float(healthy_row["Tool wear [min]"]),
        )
        self.assertGreater(fail_pred["failure_probability"], ok_pred["failure_probability"])

    def test_nasa_ims_bearing_degradation_and_hilbert_envelope(self) -> None:
        ims = load_ims_bearing_summary()
        print("\n[NASA IMS Bearings]", ims["bearings"])
        self.assertEqual(ims["rows"], 984)
        # Bearing 1 exhibits clear outer-race failure peak (>7x baseline) prior to final coast-down
        self.assertGreater(ims["bearings"]["Bearing 1"]["peak_to_baseline_ratio"], 5.0)

        # Carrier-modulated BPFO signal (no direct energy at 107.36 Hz; only carrier sidebands at 500 +- 107.36 Hz)
        fs = 2048.0
        n = 1024
        bpfo = 107.36
        carrier = 520.0
        signal = [
            float((1.0 + 0.9 * math.cos(2.0 * math.pi * bpfo * (i / fs))) * math.sin(2.0 * math.pi * carrier * (i / fs)))
            for i in range(n)
        ]
        # Rescale to exceed threshold via envelope
        signal = [v * 3.5 for v in signal]
        fft_res = analyze_fft_waveform(signal, sample_rate_hz=fs, rpm=1800.0, amplitude_alarm_threshold=2.0)
        anomaly_methods = {a["type"]: a["detectionMethod"] for a in fft_res["anomalies"]}
        print("[Hilbert Modulated BPFO Result]", fft_res["anomalies"])
        self.assertIn("BPFO_BALL_PASS_OUTER_RACE", anomaly_methods)
        self.assertEqual(anomaly_methods["BPFO_BALL_PASS_OUTER_RACE"], "hilbert_envelope")

    def test_sensor_fault_isolation_and_cost_optimizer(self) -> None:
        # Isolated vibration spike with flat thermal/acoustic/oil channels -> SENSOR_FAULT_SUSPECTED
        fault_pred = compute_rul_prediction(
            temperature_c=60.0,
            vibration_rms_g=5.5,
            bearing_pressure_bar=15.0,
            acoustic_emission_db=45.0,
            oil_contamination_ppm=10.0,
            asset_type="5-Axis CNC Milling Spindle",
        )
        self.assertTrue(fault_pred["sensor_fault_suspected"])
        self.assertEqual(fault_pred["maintenance_status"], "SENSOR_FAULT_SUSPECTED")
        self.assertTrue(fault_pred["requires_human_review"])

        # Economic optimizer should recommend dispatching strictly earlier than p50 when unplanned cost >> planned cost
        opt = optimize_maintenance_window(
            p10_rul_hours=40.0,
            p50_rul_hours=80.0,
            p90_rul_hours=120.0,
            planned_cost=1000.0,
            unplanned_cost=25000.0,
            lead_time_hours=8.0,
        )
        self.assertLess(opt["optimal_dispatch_hour"], 80)
        self.assertGreater(opt["expected_cost_savings"], 0.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
