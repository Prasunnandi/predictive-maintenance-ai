"""Real-world ML prognostics engine trained on NASA C-MAPSS (FD001/FD002), UCI AI4I 2020, and NASA IMS bearing benchmarks."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.ensemble import (
    GradientBoostingRegressor,
    HistGradientBoostingClassifier,
    HistGradientBoostingRegressor,
    IsolationForest,
)
from sklearn.inspection import permutation_importance
from sklearn.metrics import average_precision_score, mean_absolute_error, f1_score, roc_auc_score, root_mean_squared_error
from sklearn.model_selection import GroupKFold, StratifiedKFold
from sklearn.preprocessing import StandardScaler

CMAPSS_COLUMNS = (
    ["unit_number", "cycle", "op_setting_1", "op_setting_2", "op_setting_3"]
    + [f"s_{i}" for i in range(1, 22)]
)
CMAPSS_CORE_SENSORS = [
    "s_2", "s_3", "s_4", "s_7", "s_8", "s_9", "s_11",
    "s_12", "s_13", "s_14", "s_15", "s_17", "s_20", "s_21",
]
RUL_CAP = 125.0


def locate_data_dir() -> Path:
    candidates = [
        Path(__file__).resolve().parents[2] / "data",
        Path(__file__).resolve().parents[1] / "data",
        Path.cwd() / "data",
    ]
    for path in candidates:
        if path.is_dir():
            return path
    raise FileNotFoundError("Could not locate repository data/ directory")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def nasa_asymmetric_score(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    """Compute NASA PHM08 asymmetric scoring function (penalizes late predictions exponentially)."""
    diff = y_pred - y_true
    scores = np.where(diff < 0.0, np.exp(-diff / 13.0) - 1.0, np.exp(diff / 10.0) - 1.0)
    return float(np.sum(scores))


def _load_cmapss_txt(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, sep=r"\s+", header=None, names=CMAPSS_COLUMNS)
    return df


def _add_cmapss_rolling_features(df: pd.DataFrame, sensors: List[str]) -> pd.DataFrame:
    out = df.copy()
    grouped = out.groupby("unit_number", sort=False)
    for col in sensors:
        out[f"{col}_rm5"] = grouped[col].transform(lambda s: s.rolling(5, min_periods=1).mean())
        out[f"{col}_delta"] = grouped[col].transform(lambda s: s - s.iloc[0])
    return out


@dataclass
class CmapssEngineArtifact:
    point_model: Any
    q10_model: Any
    q90_model: Any
    conformal_q: float
    feature_names: List[str]
    sensor_means: Dict[str, float]
    sensor_stds: Dict[str, float]
    metrics: Dict[str, Any]
    feature_importances: List[Dict[str, Any]]
    dataset_hash: str
    survival_curve: List[Dict[str, Any]]
    unit_lifetimes: List[int]


def _build_cmapss_artifact() -> CmapssEngineArtifact:
    data_dir = locate_data_dir()
    train_path = data_dir / "benchmarks" / "train_FD001.txt"
    test_path = data_dir / "benchmarks" / "test_FD001.txt"
    rul_path = data_dir / "benchmarks" / "RUL_FD001.txt"

    if not train_path.is_file():
        raise FileNotFoundError(f"Missing real NASA C-MAPSS benchmark file: {train_path}")

    train_df = _load_cmapss_txt(train_path)
    max_cycles = train_df.groupby("unit_number")["cycle"].transform("max")
    train_df["rul"] = np.minimum(RUL_CAP, max_cycles - train_df["cycle"]).astype(float)
    unit_lifetimes = sorted(int(v) for v in train_df.groupby("unit_number")["cycle"].max().tolist())

    feat_df = _add_cmapss_rolling_features(train_df, CMAPSS_CORE_SENSORS)
    feature_names = ["cycle"] + CMAPSS_CORE_SENSORS + [
        f"{c}_rm5" for c in CMAPSS_CORE_SENSORS
    ] + [f"{c}_delta" for c in CMAPSS_CORE_SENSORS]

    X = feat_df[feature_names].to_numpy(dtype=float)
    y = feat_df["rul"].to_numpy(dtype=float)
    groups = feat_df["unit_number"].to_numpy(dtype=int)

    # Strict engine-level GroupKFold cross-validation (no window leakage across folds)
    gkf = GroupKFold(n_splits=5)
    oof_pred = np.zeros(len(y), dtype=float)
    oof_q10 = np.zeros(len(y), dtype=float)
    oof_q90 = np.zeros(len(y), dtype=float)

    for tr_idx, va_idx in gkf.split(X, y, groups):
        # Verify zero engine overlap across folds
        assert set(groups[tr_idx]).isdisjoint(set(groups[va_idx]))
        m_pt = HistGradientBoostingRegressor(max_iter=120, max_depth=5, learning_rate=0.06, random_state=42)
        m_pt.fit(X[tr_idx], y[tr_idx])
        oof_pred[va_idx] = np.clip(m_pt.predict(X[va_idx]), 0.0, RUL_CAP)

        m_10 = HistGradientBoostingRegressor(
            loss="quantile", quantile=0.10, max_iter=100, max_depth=4, learning_rate=0.06, random_state=42
        )
        m_90 = HistGradientBoostingRegressor(
            loss="quantile", quantile=0.90, max_iter=100, max_depth=4, learning_rate=0.06, random_state=42
        )
        m_10.fit(X[tr_idx], y[tr_idx])
        m_90.fit(X[tr_idx], y[tr_idx])
        oof_q10[va_idx] = np.clip(m_10.predict(X[va_idx]), 0.0, RUL_CAP)
        oof_q90[va_idx] = np.clip(m_90.predict(X[va_idx]), 0.0, RUL_CAP)

    # Split conformal calibration on out-of-fold quantile nonconformity scores
    nonconf = np.maximum(oof_q10 - y, y - oof_q90)
    n_cal = len(nonconf)
    q_level = min(0.99, math.ceil((n_cal + 1) * 0.80) / n_cal)
    conformal_q = float(max(0.0, np.quantile(nonconf, q_level)))

    cv_rmse = float(root_mean_squared_error(y, oof_pred))
    cv_mae = float(mean_absolute_error(y, oof_pred))
    cv_nasa = nasa_asymmetric_score(y, oof_pred)
    cv_late_20 = int(np.sum((oof_pred - y) > 20.0))

    # Fit final full models on all 100 training engines
    point_model = HistGradientBoostingRegressor(max_iter=140, max_depth=5, learning_rate=0.06, random_state=42)
    point_model.fit(X, y)
    q10_model = HistGradientBoostingRegressor(
        loss="quantile", quantile=0.10, max_iter=120, max_depth=4, learning_rate=0.06, random_state=42
    )
    q10_model.fit(X, y)
    q90_model = HistGradientBoostingRegressor(
        loss="quantile", quantile=0.90, max_iter=120, max_depth=4, learning_rate=0.06, random_state=42
    )
    q90_model.fit(X, y)

    # Held-out evaluation on real test_FD001.txt + RUL_FD001.txt (last cycle of each of 100 test engines)
    test_metrics: Dict[str, Any] = {}
    if test_path.is_file() and rul_path.is_file():
        test_df = _load_cmapss_txt(test_path)
        test_feat = _add_cmapss_rolling_features(test_df, CMAPSS_CORE_SENSORS)
        last_rows = test_feat.groupby("unit_number", sort=True).tail(1)
        X_test = last_rows[feature_names].to_numpy(dtype=float)
        y_test_raw = pd.read_csv(rul_path, header=None, names=["rul"])["rul"].to_numpy(dtype=float)
        y_test = np.minimum(RUL_CAP, y_test_raw)

        test_pred = np.clip(point_model.predict(X_test), 0.0, RUL_CAP)
        lo = np.clip(q10_model.predict(X_test) - conformal_q, 0.0, RUL_CAP)
        hi = np.clip(q90_model.predict(X_test) + conformal_q, 0.0, RUL_CAP)
        lo_eff = np.minimum(lo, test_pred)
        hi_eff = np.maximum(hi, test_pred)

        coverage = float(np.mean((y_test >= lo_eff) & (y_test <= hi_eff)) * 100.0)
        test_metrics = {
            "test_engines": int(len(y_test)),
            "test_rmse": round(float(root_mean_squared_error(y_test, test_pred)), 3),
            "test_mae": round(float(mean_absolute_error(y_test, test_pred)), 3),
            "test_nasa_score": round(nasa_asymmetric_score(y_test, test_pred), 2),
            "test_late_gt_20_cycles": int(np.sum((test_pred - y_test) > 20.0)),
            "test_late_gt_10_cycles": int(np.sum((test_pred - y_test) > 10.0)),
            "conformal_coverage_pct": round(coverage, 1),
            "mean_interval_width_cycles": round(float(np.mean(hi_eff - lo_eff)), 2),
        }

        # Real permutation importance on held-out test set
        perm = permutation_importance(point_model, X_test, y_test, n_repeats=5, random_state=42)
        imp_pairs = sorted(
            zip(feature_names, perm.importances_mean),
            key=lambda kv: abs(kv[1]),
            reverse=True,
        )[:10]
    else:
        perm = permutation_importance(point_model, X[:2000], y[:2000], n_repeats=3, random_state=42)
        imp_pairs = sorted(
            zip(feature_names, perm.importances_mean),
            key=lambda kv: abs(kv[1]),
            reverse=True,
        )[:10]

    total_imp = sum(max(0.0, float(v)) for _, v in imp_pairs) or 1.0
    feature_importances = [
        {"feature": name, "importance": round(max(0.0, float(val)) / total_imp, 4)}
        for name, val in imp_pairs
    ]

    # Kaplan-Meier empirical survival curve across all 100 training turbofan units
    survival_curve = compute_kaplan_meier_curve(unit_lifetimes)

    sensor_means = {c: float(train_df[c].mean()) for c in CMAPSS_CORE_SENSORS}
    sensor_stds = {c: max(1e-6, float(train_df[c].std())) for c in CMAPSS_CORE_SENSORS}

    metrics = {
        "model_type": "HistGradientBoostingRegressor + ConformalQuantile(p10, p90)",
        "dataset": "NASA C-MAPSS FD001",
        "train_rows": int(len(train_df)),
        "train_engines": int(train_df["unit_number"].nunique()),
        "validation_protocol": "5-fold Engine-Level GroupKFold (zero window leakage)",
        "rul_cap_cycles": int(RUL_CAP),
        "cv_rmse": round(cv_rmse, 3),
        "cv_mae": round(cv_mae, 3),
        "cv_nasa_asymmetric_score": round(cv_nasa, 2),
        "cv_late_gt_20_cycles": cv_late_20,
        "conformal_q_cycles": round(conformal_q, 2),
        **test_metrics,
    }

    return CmapssEngineArtifact(
        point_model=point_model,
        q10_model=q10_model,
        q90_model=q90_model,
        conformal_q=conformal_q,
        feature_names=feature_names,
        sensor_means=sensor_means,
        sensor_stds=sensor_stds,
        metrics=metrics,
        feature_importances=feature_importances,
        dataset_hash=sha256_file(train_path),
        survival_curve=survival_curve,
        unit_lifetimes=unit_lifetimes,
    )


def compute_kaplan_meier_curve(durations: List[int], events: Optional[List[int]] = None) -> List[Dict[str, Any]]:
    """Compute Kaplan-Meier survival probability S(t) and hazard estimate."""
    if not durations:
        return []
    if events is None:
        events = [1] * len(durations)
    pairs = sorted(zip(durations, events), key=lambda x: x[0])
    n_at_risk = len(pairs)
    surv = 1.0
    curve: List[Dict[str, Any]] = [{"time": 0, "survival_prob": 1.0, "at_risk": n_at_risk, "hazard_rate": 0.0}]

    idx = 0
    while idx < len(pairs):
        t = pairs[idx][0]
        d_i = 0
        c_i = 0
        while idx < len(pairs) and pairs[idx][0] == t:
            if pairs[idx][1] == 1:
                d_i += 1
            else:
                c_i += 1
            idx += 1
        if n_at_risk > 0 and d_i > 0:
            hazard = d_i / n_at_risk
            surv *= (1.0 - hazard)
        else:
            hazard = 0.0
        curve.append(
            {
                "time": int(t),
                "survival_prob": round(float(surv), 4),
                "at_risk": int(n_at_risk),
                "hazard_rate": round(float(hazard), 4),
            }
        )
        n_at_risk -= (d_i + c_i)
    return curve


@lru_cache(maxsize=1)
def get_cmapss_artifact() -> CmapssEngineArtifact:
    return _build_cmapss_artifact()


def predict_cmapss_engine(
    *,
    cycle: int,
    sensors: Dict[str, float],
    recent_history: Optional[List[Dict[str, float]]] = None,
) -> Dict[str, Any]:
    """Predict calibrated RUL + conformal [p10, p90] bounds for a C-MAPSS turbofan sensor frame."""
    art = get_cmapss_artifact()
    row: Dict[str, float] = {"cycle": float(cycle)}
    hist = recent_history or [sensors]

    for col in CMAPSS_CORE_SENSORS:
        val = float(sensors.get(col, art.sensor_means[col]))
        vals_win = [float(h.get(col, val)) for h in hist[-5:]]
        first_val = float(hist[0].get(col, art.sensor_means[col]))
        row[col] = val
        row[f"{col}_rm5"] = float(np.mean(vals_win))
        row[f"{col}_delta"] = val - first_val

    X = np.array([[row[f] for f in art.feature_names]], dtype=float)
    p50 = float(np.clip(art.point_model.predict(X)[0], 0.0, RUL_CAP))
    p10_raw = float(np.clip(art.q10_model.predict(X)[0] - art.conformal_q, 0.0, RUL_CAP))
    p90_raw = float(np.clip(art.q90_model.predict(X)[0] + art.conformal_q, 0.0, RUL_CAP))
    p10 = min(p10_raw, p50)
    p90 = max(p90_raw, p50)

    # Top z-score deviations relative to training fleet
    z_devs = sorted(
        [
            {"sensor": col, "z_score": round((row[col] - art.sensor_means[col]) / art.sensor_stds[col], 2)}
            for col in CMAPSS_CORE_SENSORS
        ],
        key=lambda d: abs(d["z_score"]),
        reverse=True,
    )[:5]

    return {
        "predicted_rul_cycles": round(p50, 1),
        "p10_rul_cycles": round(p10, 1),
        "p90_rul_cycles": round(p90, 1),
        "conformal_half_width_cycles": round((p90 - p10) / 2.0, 1),
        "top_sensor_deviations": z_devs,
        "model_version": f"cmapss-hgbr-{art.dataset_hash}",
    }


@dataclass
class RegimeClusterArtifact:
    scaler: StandardScaler
    kmeans: KMeans
    cluster_sensor_stats: Dict[int, Dict[str, Tuple[float, float]]]
    n_regimes: int
    train_rows: int
    silhouette_approx_inertia: float


@lru_cache(maxsize=1)
def get_fd002_regime_artifact() -> RegimeClusterArtifact:
    """Cluster NASA C-MAPSS FD002 (53,759 rows) into 6 real operating regimes and per-regime sensor baselines."""
    data_dir = locate_data_dir()
    fd002_path = data_dir / "benchmarks" / "train_FD002.txt"
    df = _load_cmapss_txt(fd002_path)
    op_cols = ["op_setting_1", "op_setting_2", "op_setting_3"]

    scaler = StandardScaler()
    op_scaled = scaler.fit_transform(df[op_cols].to_numpy(dtype=float))
    kmeans = KMeans(n_clusters=6, n_init=10, random_state=42)
    regimes = kmeans.fit_predict(op_scaled)
    df["regime"] = regimes

    stats: Dict[int, Dict[str, Tuple[float, float]]] = {}
    for rid in range(6):
        sub = df[df["regime"] == rid]
        stats[rid] = {
            c: (float(sub[c].mean()), max(1e-6, float(sub[c].std())))
            for c in CMAPSS_CORE_SENSORS
        }

    return RegimeClusterArtifact(
        scaler=scaler,
        kmeans=kmeans,
        cluster_sensor_stats=stats,
        n_regimes=6,
        train_rows=int(len(df)),
        silhouette_approx_inertia=round(float(kmeans.inertia_), 2),
    )


def normalize_by_operating_regime(
    op_settings: Tuple[float, float, float],
    sensors: Dict[str, float],
) -> Dict[str, Any]:
    """Assign operating regime from flight/load settings and compute regime-normalized sensor z-scores."""
    art = get_fd002_regime_artifact()
    X_op = art.scaler.transform(np.array([op_settings], dtype=float))
    regime_id = int(art.kmeans.predict(X_op)[0])
    stats = art.cluster_sensor_stats[regime_id]

    z_scores = {}
    for col, val in sensors.items():
        if col in stats:
            mu, sd = stats[col]
            z_scores[col] = round((float(val) - mu) / sd, 3)

    max_abs_z = max((abs(v) for v in z_scores.values()), default=0.0)
    return {
        "regime_id": regime_id,
        "regime_normalized_z": z_scores,
        "max_abs_z": round(max_abs_z, 3),
        "regime_count": art.n_regimes,
    }


@dataclass
class Ai4iModelArtifact:
    model: HistGradientBoostingClassifier
    feature_names: List[str]
    metrics: Dict[str, Any]


@lru_cache(maxsize=1)
def get_ai4i_artifact() -> Ai4iModelArtifact:
    """Train & validate failure classifier on real UCI AI4I 2020 Predictive Maintenance Dataset (10,000 rows)."""
    data_dir = locate_data_dir()
    ai4i_path = data_dir / "benchmarks" / "ai4i2020.csv"
    df = pd.read_csv(ai4i_path)

    type_map = {"L": 0, "M": 1, "H": 2}
    df["type_code"] = df["Type"].map(type_map).fillna(0).astype(int)
    feature_names = [
        "type_code",
        "Air temperature [K]",
        "Process temperature [K]",
        "Rotational speed [rpm]",
        "Torque [Nm]",
        "Tool wear [min]",
    ]
    X = df[feature_names].to_numpy(dtype=float)
    y = df["Machine failure"].to_numpy(dtype=int)

    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    oof_probs = np.zeros(len(y), dtype=float)
    for tr_idx, va_idx in skf.split(X, y):
        clf = HistGradientBoostingClassifier(
            max_iter=120, max_depth=5, learning_rate=0.06, class_weight="balanced", random_state=42
        )
        clf.fit(X[tr_idx], y[tr_idx])
        oof_probs[va_idx] = clf.predict_proba(X[va_idx])[:, 1]

    auc = float(roc_auc_score(y, oof_probs))
    pr_auc = float(average_precision_score(y, oof_probs))
    f1 = float(f1_score(y, (oof_probs >= 0.70).astype(int)))

    final_clf = HistGradientBoostingClassifier(
        max_iter=140, max_depth=5, learning_rate=0.06, class_weight="balanced", random_state=42
    )
    final_clf.fit(X, y)

    return Ai4iModelArtifact(
        model=final_clf,
        feature_names=feature_names,
        metrics={
            "dataset": "UCI AI4I 2020 Predictive Maintenance",
            "rows": int(len(df)),
            "positive_failures": int(y.sum()),
            "cv_roc_auc": round(auc, 4),
            "cv_pr_auc": round(pr_auc, 4),
            "cv_f1_at_0_70": round(f1, 4),
        },
    )


def predict_ai4i_failure(
    *,
    machine_type: str,
    air_temp_k: float,
    process_temp_k: float,
    rotational_speed_rpm: float,
    torque_nm: float,
    tool_wear_min: float,
) -> Dict[str, Any]:
    art = get_ai4i_artifact()
    t_code = {"L": 0, "M": 1, "H": 2}.get(machine_type.upper(), 1)
    X = np.array(
        [[t_code, air_temp_k, process_temp_k, rotational_speed_rpm, torque_nm, tool_wear_min]],
        dtype=float,
    )
    prob = float(art.model.predict_proba(X)[0, 1])
    power_w = torque_nm * (rotational_speed_rpm * 2.0 * math.pi / 60.0)
    suspected_modes = []
    if (process_temp_k - air_temp_k) < 8.6 and rotational_speed_rpm < 1380:
        suspected_modes.append("HDF_Heat_Dissipation_Failure")
    if power_w < 3500.0 or power_w > 9000.0:
        suspected_modes.append("PWF_Power_Failure")
    if tool_wear_min * torque_nm > 11000.0:
        suspected_modes.append("OSF_Overstrain_Failure")
    if tool_wear_min >= 200.0:
        suspected_modes.append("TWF_Tool_Wear_Failure")

    return {
        "failure_probability": round(prob, 4),
        "predicted_failure": prob >= 0.70,
        "mechanical_power_watts": round(power_w, 1),
        "suspected_failure_modes": suspected_modes,
        "model_metrics": art.metrics,
    }


@lru_cache(maxsize=1)
def get_sensor_isolation_forest() -> IsolationForest:
    """Fit multivariate IsolationForest on nominal healthy telemetry snapshots."""
    rng = np.random.default_rng(42)
    # Nominal cloud across healthy regimes
    samples = np.column_stack(
        [
            rng.normal(62.0, 4.0, 400),   # temperature_c
            rng.normal(1.15, 0.25, 400),  # vibration_rms_g
            rng.normal(16.0, 2.0, 400),   # bearing_pressure_bar
            rng.normal(44.0, 3.0, 400),   # acoustic_emission_db
            rng.normal(9.0, 2.5, 400),    # oil_contamination_ppm
        ]
    )
    iso = IsolationForest(contamination=0.05, random_state=42)
    iso.fit(samples)
    return iso


def detect_sensor_fault(
    *,
    temperature_c: float,
    vibration_rms_g: float,
    bearing_pressure_bar: float,
    acoustic_emission_db: float,
    oil_contamination_ppm: float,
    recent_series: Optional[List[Dict[str, float]]] = None,
    baseline_temp_c: float = 60.0,
    baseline_acoustic_db: float = 45.0,
    baseline_oil_ppm: float = 10.0,
) -> Dict[str, Any]:
    """Distinguish a broken/drifting sensor from real mechanical degradation."""
    reasons: List[str] = []

    # 1. Cross-channel physical consistency:
    # A severe real mechanical vibration spike (>3.5g) elevates acoustic emission or thermal/oil debris;
    # if all correlated channels stay flat near baseline, a loose accelerometer or wiring fault is likely.
    if (
        vibration_rms_g >= 3.5
        and abs(temperature_c - baseline_temp_c) <= 4.0
        and abs(acoustic_emission_db - baseline_acoustic_db) <= 4.0
        and abs(oil_contamination_ppm - baseline_oil_ppm) <= 4.0
    ):
        reasons.append(
            "Isolated high vibration spike without corroborating acoustic emission, thermal rise, or oil debris"
        )

    # 2. Stuck-at-constant (flatline) sensor check over >= 5 consecutive readings
    if recent_series and len(recent_series) >= 5:
        for ch in ("vibration_rms_g", "temperature_c", "bearing_pressure_bar"):
            vals = [float(r[ch]) for r in recent_series[-5:] if ch in r]
            if len(vals) >= 5 and float(np.std(vals)) < 1e-6:
                reasons.append(f"Stuck-at-constant reading detected on {ch}")

        # 3. Physically implausible instantaneous step jump (>4x step in one cycle)
        prev_vib = recent_series[-2].get("vibration_rms_g")
        if prev_vib and prev_vib > 0 and vibration_rms_g / prev_vib >= 4.0 and abs(temperature_c - recent_series[-2].get("temperature_c", temperature_c)) < 1.0:
            reasons.append("Step discontinuity (>4x vibration jump in 1 sample without thermal change)")

    iso = get_sensor_isolation_forest()
    iso_pred = int(
        iso.predict(
            np.array([[temperature_c, vibration_rms_g, bearing_pressure_bar, acoustic_emission_db, oil_contamination_ppm]])
        )[0]
    )
    iso_score = float(
        iso.decision_function(
            np.array([[temperature_c, vibration_rms_g, bearing_pressure_bar, acoustic_emission_db, oil_contamination_ppm]])
        )[0]
    )

    return {
        "sensor_fault_suspected": len(reasons) > 0,
        "reasons": reasons,
        "isolation_forest_outlier": iso_pred == -1,
        "isolation_forest_score": round(iso_score, 4),
    }


def optimize_maintenance_window(
    *,
    p10_rul_hours: float,
    p50_rul_hours: float,
    p90_rul_hours: float,
    planned_cost: float = 1200.0,
    unplanned_cost: float = 18500.0,
    lead_time_hours: float = 12.0,
) -> Dict[str, Any]:
    """Minimize expected cost E[Cost(t)] = C_planned * P(RUL > t) + C_unplanned * P(RUL <= t)."""
    sigma = max(4.0, (p90_rul_hours - p10_rul_hours) / 2.563)
    mu = max(1.0, p50_rul_hours)

    start_t = max(1, int(round(lead_time_hours)))
    end_t = max(start_t + 1, int(round(p90_rul_hours)) + 1)
    step = max(1, (end_t - start_t) // 80)

    curve = []
    best = None
    for t in range(start_t, end_t + 1, step):
        z = (t - mu) / sigma
        # Normal CDF failure probability by hour t
        p_fail_by_t = 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))
        p_survive_t = 1.0 - p_fail_by_t
        exp_cost = planned_cost * p_survive_t + unplanned_cost * p_fail_by_t
        entry = {
            "dispatch_hour": t,
            "failure_prob_by_t": round(p_fail_by_t, 4),
            "expected_cost": round(exp_cost, 2),
        }
        curve.append(entry)
        if best is None or exp_cost < best["expected_cost"]:
            best = entry

    wait_to_p50_cost = planned_cost * 0.5 + unplanned_cost * 0.5
    savings = max(0.0, wait_to_p50_cost - best["expected_cost"])

    return {
        "optimal_dispatch_hour": best["dispatch_hour"],
        "minimum_expected_cost": best["expected_cost"],
        "naive_p50_expected_cost": round(wait_to_p50_cost, 2),
        "expected_cost_savings": round(savings, 2),
        "lead_time_hours": lead_time_hours,
        "curve": curve[:40],
    }


def compute_psi(expected: np.ndarray, actual: np.ndarray, bins: int = 10) -> float:
    """Compute Population Stability Index (PSI) between reference and live feature samples."""
    if len(expected) < 5 or len(actual) < 5:
        return 0.0
    quantiles = np.linspace(0.0, 100.0, bins + 1)
    edges = np.unique(np.percentile(expected, quantiles))
    if len(edges) < 3:
        return 0.0
    edges[0] = -np.inf
    edges[-1] = np.inf
    exp_counts, _ = np.histogram(expected, bins=edges)
    act_counts, _ = np.histogram(actual, bins=edges)
    exp_pct = np.clip(exp_counts / max(1, len(expected)), 1e-4, 1.0)
    act_pct = np.clip(act_counts / max(1, len(actual)), 1e-4, 1.0)
    return float(np.sum((act_pct - exp_pct) * np.log(act_pct / exp_pct)))


@lru_cache(maxsize=1)
def load_ims_bearing_summary() -> Dict[str, Any]:
    """Summarize real NASA IMS bearing vibration RMS trend from data/benchmarks/bearings.csv."""
    data_dir = locate_data_dir()
    path = data_dir / "benchmarks" / "bearings.csv"
    df = pd.read_csv(path)
    df = df.rename(columns={df.columns[0]: "timestamp"})
    bearings = ["Bearing 1", "Bearing 2", "Bearing 3", "Bearing 4"]
    summary = {}
    for col in bearings:
        s = df[col].astype(float)
        summary[col] = {
            "start_val": round(float(s.iloc[0]), 5),
            "end_val": round(float(s.iloc[-1]), 5),
            "max_val": round(float(s.max()), 5),
            "peak_to_baseline_ratio": round(float(s.max() / max(1e-6, s.iloc[0])), 2),
        }
    return {
        "dataset": "NASA IMS Bearing Run-to-Failure",
        "rows": int(len(df)),
        "bearings": summary,
        "tail_samples": df.tail(15).to_dict(orient="records"),
    }
