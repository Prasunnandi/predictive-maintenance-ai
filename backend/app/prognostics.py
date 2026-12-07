"""Domain-calibrated prognostics, RUL estimation, and FFT spectral diagnostics."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class AssetBaseline:
    asset_class: str
    temp_c: float
    temp_scale: float
    vib_g: float
    vib_scale: float
    pres_bar: float
    min_safe_pres_bar: float
    pres_scale: float
    acoustic_db: float
    acoustic_scale: float
    oil_ppm: float
    oil_scale: float


ASSET_BASELINES: Dict[str, AssetBaseline] = {
    "default": AssetBaseline(
        asset_class="default",
        temp_c=60.0,
        temp_scale=40.0,
        vib_g=1.0,
        vib_scale=3.0,
        pres_bar=15.0,
        min_safe_pres_bar=10.0,
        pres_scale=15.0,
        acoustic_db=45.0,
        acoustic_scale=35.0,
        oil_ppm=10.0,
        oil_scale=50.0,
    ),
    "cnc_spindle": AssetBaseline(
        asset_class="cnc_spindle",
        temp_c=60.0,
        temp_scale=35.0,
        vib_g=1.0,
        vib_scale=3.5,
        pres_bar=15.0,
        min_safe_pres_bar=11.0,
        pres_scale=12.0,
        acoustic_db=45.0,
        acoustic_scale=35.0,
        oil_ppm=10.0,
        oil_scale=40.0,
    ),
    "gas_turbine": AssetBaseline(
        asset_class="gas_turbine",
        temp_c=126.0,
        temp_scale=32.0,
        vib_g=1.5,
        vib_scale=3.0,
        pres_bar=26.0,
        min_safe_pres_bar=18.0,
        pres_scale=15.0,
        acoustic_db=55.0,
        acoustic_scale=35.0,
        oil_ppm=14.0,
        oil_scale=45.0,
    ),
    "hydraulic_pump": AssetBaseline(
        asset_class="hydraulic_pump",
        temp_c=60.0,
        temp_scale=40.0,
        vib_g=1.0,
        vib_scale=3.0,
        pres_bar=16.5,
        min_safe_pres_bar=11.0,
        pres_scale=15.0,
        acoustic_db=45.0,
        acoustic_scale=35.0,
        oil_ppm=10.0,
        oil_scale=50.0,
    ),
    "gas_compressor": AssetBaseline(
        asset_class="gas_compressor",
        temp_c=75.0,
        temp_scale=42.0,
        vib_g=1.2,
        vib_scale=3.0,
        pres_bar=18.0,
        min_safe_pres_bar=12.0,
        pres_scale=15.0,
        acoustic_db=48.0,
        acoustic_scale=35.0,
        oil_ppm=12.0,
        oil_scale=45.0,
    ),
    "induction_motor": AssetBaseline(
        asset_class="induction_motor",
        temp_c=58.0,
        temp_scale=40.0,
        vib_g=1.0,
        vib_scale=3.0,
        pres_bar=13.5,
        min_safe_pres_bar=9.0,
        pres_scale=15.0,
        acoustic_db=42.0,
        acoustic_scale=35.0,
        oil_ppm=8.0,
        oil_scale=50.0,
    ),
}


def resolve_asset_class(
    asset_type: Optional[str] = None,
    asset_id: Optional[str] = None,
) -> str:
    """Map an asset type or asset ID hint to a calibrated baseline key."""
    hint = f"{asset_type or ''} {asset_id or ''}".lower()
    if any(k in hint for k in ("turbine", "turbofan")):
        return "gas_turbine"
    if any(k in hint for k in ("cnc", "spindle")):
        return "cnc_spindle"
    if any(k in hint for k in ("pump", "hydraulic")):
        return "hydraulic_pump"
    if any(k in hint for k in ("comp", "compressor")):
        return "gas_compressor"
    if any(k in hint for k in ("motor", "drive")):
        return "induction_motor"
    if asset_type and asset_type.strip().lower() in ASSET_BASELINES:
        return asset_type.strip().lower()
    return "default"


def compute_rul_prediction(
    *,
    temperature_c: float,
    vibration_rms_g: float,
    bearing_pressure_bar: float,
    acoustic_emission_db: float,
    oil_contamination_ppm: float,
    asset_type: Optional[str] = None,
    asset_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Estimate RUL, failure probability, and multi-factor attribution."""
    asset_class = resolve_asset_class(asset_type=asset_type, asset_id=asset_id)
    base = ASSET_BASELINES[asset_class]

    vib_score = max(0.0, (vibration_rms_g - base.vib_g) / base.vib_scale)
    temp_score = max(0.0, (temperature_c - base.temp_c) / base.temp_scale)
    acoustic_score = max(0.0, (acoustic_emission_db - base.acoustic_db) / base.acoustic_scale)
    oil_score = max(0.0, (oil_contamination_ppm - base.oil_ppm) / base.oil_scale)

    # Bidirectional pressure penalty: captures both over-pressure and starvation drops.
    over_pres = max(0.0, (bearing_pressure_bar - base.pres_bar) / base.pres_scale)
    under_pres = (
        max(0.0, (base.min_safe_pres_bar - bearing_pressure_bar) / base.min_safe_pres_bar)
        if base.min_safe_pres_bar > 0
        else 0.0
    )
    pres_score = max(over_pres, under_pres * 1.5)

    degradation_idx = (
        0.35 * vib_score
        + 0.25 * temp_score
        + 0.15 * acoustic_score
        + 0.15 * oil_score
        + 0.10 * pres_score
    )

    # Severe lubrication pressure collapse escalates degradation floor even before vibration spikes.
    if under_pres >= 0.45:
        degradation_idx = max(degradation_idx, 0.55 + 0.35 * under_pres)

    failure_probability = min(99.0, max(1.0, round(degradation_idx * 100.0, 1)))

    # Smooth monotonic decay curve (eliminates abrupt step-cliff jumps at 25% and 70%).
    rul_hours = max(12, int(round(2600.0 * math.exp(-0.045 * failure_probability))))
    p10_rul_hours = max(8, int(round(rul_hours * 0.82)))
    p90_rul_hours = int(round(rul_hours * 1.18))

    if failure_probability > 70.0:
        status = "CRITICAL_ALERT"
        rec_action = "Immediate technician dispatch required: imminent component failure."
    elif failure_probability > 25.0:
        status = "DEGRADED_WARNING"
        rec_action = "Plan maintenance inspection within next scheduled work shift."
    else:
        status = "HEALTHY_NOMINAL"
        rec_action = "Nominal operating parameters. Maintain continuous sensor telemetry."

    features = {
        "vibration_rms_g": round(vib_score, 4),
        "temperature_c": round(temp_score, 4),
        "acoustic_emission_db": round(acoustic_score, 4),
        "oil_contamination_ppm": round(oil_score, 4),
        "bearing_pressure_bar": round(pres_score, 4),
    }
    ranked_features = sorted(features.items(), key=lambda kv: kv[1], reverse=True)
    top_feature, top_score = ranked_features[0]
    anomalous_feature = top_feature if top_score >= 0.12 else "none"
    contributing_factors = [
        {"feature": name, "normalized_deviation": score}
        for name, score in ranked_features
        if score >= 0.12
    ]

    return {
        "estimated_rul_hours": rul_hours,
        "p10_rul_hours": p10_rul_hours,
        "p90_rul_hours": p90_rul_hours,
        "failure_probability_pct": failure_probability,
        "maintenance_status": status,
        "primary_anomalous_feature": anomalous_feature,
        "contributing_factors": contributing_factors,
        "recommended_action": rec_action,
        "degradation_index": round(degradation_idx, 3),
        "asset_class_applied": asset_class,
        "pressure_starvation_detected": under_pres > 0.2,
    }


def compute_bearing_fault_frequencies(
    rpm: float = 1800.0,
    num_balls: int = 9,
    ball_diameter_mm: float = 7.94,
    pitch_diameter_mm: float = 39.04,
    contact_angle_deg: float = 0.0,
) -> Dict[str, float]:
    """Compute characteristic rolling-element bearing defect frequencies in Hz."""
    f_r = rpm / 60.0
    ratio = (ball_diameter_mm / pitch_diameter_mm) * math.cos(math.radians(contact_angle_deg))
    bpfo = (num_balls / 2.0) * f_r * (1.0 - ratio)
    bpfi = (num_balls / 2.0) * f_r * (1.0 + ratio)
    bsf = (pitch_diameter_mm / (2.0 * ball_diameter_mm)) * f_r * (1.0 - ratio * ratio)
    ftf = 0.5 * f_r * (1.0 - ratio)
    return {
        "runningSpeed1X": round(f_r, 2),
        "misalignment2X": round(2.0 * f_r, 2),
        "bpfo": round(bpfo, 2),
        "bpfi": round(bpfi, 2),
        "bsf": round(bsf, 2),
        "ftf": round(ftf, 2),
    }


def analyze_fft_waveform(
    signal: List[float],
    sample_rate_hz: float = 2048.0,
    rpm: float = 1800.0,
    amplitude_alarm_threshold: float = 2.5,
) -> Dict[str, Any]:
    """Compute single-sided Hanning-windowed FFT spectrum and ISO 10816 anomaly diagnosis."""
    if len(signal) < 64:
        raise ValueError("Vibration signal requires at least 64 samples for FFT analysis.")
    if sample_rate_hz <= 0 or rpm <= 0 or amplitude_alarm_threshold <= 0:
        raise ValueError("sample_rate_hz, rpm, and amplitude_alarm_threshold must be positive.")

    n = 1
    while n * 2 <= len(signal):
        n *= 2

    # Hanning window with energy compensation factor matching fftAnalyzer.js
    hanning_scale = 2.0
    windowed = [
        signal[i] * (0.5 * (1.0 - math.cos((2.0 * math.pi * i) / (n - 1))))
        for i in range(n)
    ]

    # Use cmath-free standard FFT via numpy
    import numpy as np

    fft_vals = np.fft.rfft(np.asarray(windowed, dtype=float))
    num_bins = len(fft_vals) - 1  # Exclude Nyquist bin to match N/2 single-sided bins
    resolution_hz = sample_rate_hz / n

    frequencies = [0.0] + [round(i * resolution_hz, 2) for i in range(1, num_bins)]
    amplitudes = [round(float(np.abs(fft_vals[0])) / n, 4)] + [
        round((float(np.abs(fft_vals[i])) * 2.0 * hanning_scale) / n, 4)
        for i in range(1, num_bins)
    ]

    overall_rms = round(math.sqrt(sum(a * a for a in amplitudes) / 2.0), 3)
    fault_freqs = compute_bearing_fault_frequencies(rpm=rpm)

    min_prominence = amplitude_alarm_threshold * 0.25
    peaks = []
    for i in range(1, len(amplitudes) - 1):
        if (
            amplitudes[i] > amplitudes[i - 1]
            and amplitudes[i] > amplitudes[i + 1]
            and amplitudes[i] >= min_prominence
        ):
            peaks.append({"frequencyHz": frequencies[i], "amplitude": amplitudes[i]})
    peaks.sort(key=lambda p: p["amplitude"], reverse=True)

    freq_tolerance = max(resolution_hz * 1.5, 2.5)
    defect_specs = [
        ("UNBALANCE_1X", fault_freqs["runningSpeed1X"], "Mechanical Unbalance (1X)"),
        ("MISALIGNMENT_2X", fault_freqs["misalignment2X"], "Shaft Misalignment (2X)"),
        ("BPFO_BALL_PASS_OUTER_RACE", fault_freqs["bpfo"], "Outer Race Defect (BPFO)"),
        ("BPFI_BALL_PASS_INNER_RACE", fault_freqs["bpfi"], "Inner Race Defect (BPFI)"),
        ("BSF_BALL_SPIN_FREQUENCY", fault_freqs["bsf"], "Rolling Element Defect (BSF)"),
        ("FTF_CAGE_FREQUENCY", fault_freqs["ftf"], "Cage Defect (FTF)"),
    ]
    anomalies = []
    for defect_type, target_freq, label in defect_specs:
        matched = next((p for p in peaks if abs(p["frequencyHz"] - target_freq) <= freq_tolerance), None)
        if matched and matched["amplitude"] >= amplitude_alarm_threshold * 0.6:
            if matched["amplitude"] >= amplitude_alarm_threshold * 1.5:
                sev = "CRITICAL"
            elif matched["amplitude"] >= amplitude_alarm_threshold:
                sev = "ALARM"
            else:
                sev = "WATCH"
            anomalies.append(
                {
                    "type": defect_type,
                    "label": label,
                    "targetFrequencyHz": target_freq,
                    "observedFrequencyHz": matched["frequencyHz"],
                    "amplitude": matched["amplitude"],
                    "severity": sev,
                }
            )

    if any(a["severity"] == "CRITICAL" for a in anomalies) or overall_rms > 7.1:
        severity = "CRITICAL"
        rec = "Urgent: Stop machine and perform emergency bearing replacement and balance inspection."
    elif any(a["severity"] == "ALARM" for a in anomalies) or overall_rms > 4.5:
        severity = "ALARM"
        rec = "Schedule maintenance inspection within 7 days; lubricate bearing and inspect alignment."
    elif any(a["severity"] == "WATCH" for a in anomalies) or overall_rms > 2.8:
        severity = "WATCH"
        rec = "Monitor vibration trend; schedule check during next planned operational downtime."
    else:
        severity = "NORMAL"
        rec = "Asset operating within normal vibration thresholds."

    return {
        "severity": severity,
        "overallRmsMmSec": overall_rms,
        "operatingRpm": rpm,
        "fftSize": n,
        "spectralResolutionHz": round(resolution_hz, 4),
        "faultFrequencies": fault_freqs,
        "prominentPeaks": peaks[:5],
        "anomalies": anomalies,
        "recommendedAction": rec,
    }
