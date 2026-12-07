"""Domain-calibrated prognostics, sensor-fault isolation, and Hilbert envelope FFT diagnostics."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import numpy as np
from scipy.signal import butter, filtfilt, hilbert

from app.ml_engine import detect_sensor_fault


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
    recent_series: Optional[List[Dict[str, float]]] = None,
) -> Dict[str, Any]:
    """Estimate calibrated RUL, failure risk, sensor-fault isolation, and safety-review flags."""
    asset_class = resolve_asset_class(asset_type=asset_type, asset_id=asset_id)
    base = ASSET_BASELINES[asset_class]

    vib_score = max(0.0, (vibration_rms_g - base.vib_g) / base.vib_scale)
    temp_score = max(0.0, (temperature_c - base.temp_c) / base.temp_scale)
    acoustic_score = max(0.0, (acoustic_emission_db - base.acoustic_db) / base.acoustic_scale)
    oil_score = max(0.0, (oil_contamination_ppm - base.oil_ppm) / base.oil_scale)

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

    if under_pres >= 0.45:
        degradation_idx = max(degradation_idx, 0.55 + 0.35 * under_pres)

    failure_probability = min(99.0, max(1.0, round(degradation_idx * 100.0, 1)))

    rul_hours = max(12, int(round(2600.0 * math.exp(-0.045 * failure_probability))))
    p10_rul_hours = max(8, int(round(rul_hours * 0.82)))
    p90_rul_hours = int(round(rul_hours * 1.18))

    sensor_fault = detect_sensor_fault(
        temperature_c=temperature_c,
        vibration_rms_g=vibration_rms_g,
        bearing_pressure_bar=bearing_pressure_bar,
        acoustic_emission_db=acoustic_emission_db,
        oil_contamination_ppm=oil_contamination_ppm,
        recent_series=recent_series,
        baseline_temp_c=base.temp_c,
        baseline_acoustic_db=base.acoustic_db,
        baseline_oil_ppm=base.oil_ppm,
    )

    if sensor_fault["sensor_fault_suspected"]:
        status = "SENSOR_FAULT_SUSPECTED"
        rec_action = (
            "Hold mechanical shutdown: verify sensor wiring/calibration before dispatching teardown crew."
        )
    elif failure_probability > 70.0:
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

    review_reasons: List[str] = []
    if sensor_fault["sensor_fault_suspected"]:
        review_reasons.extend(sensor_fault["reasons"])
    if under_pres > 0.2:
        review_reasons.append("Bearing lubrication pressure below safe minimum envelope")
    if abs(failure_probability - 25.0) <= 3.0 or abs(failure_probability - 70.0) <= 3.0:
        review_reasons.append("Failure probability sits within +-3% of decision threshold boundary")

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
        "sensor_fault_suspected": sensor_fault["sensor_fault_suspected"],
        "sensor_fault_reasons": sensor_fault["reasons"],
        "isolation_forest_outlier": sensor_fault["isolation_forest_outlier"],
        "requires_human_review": len(review_reasons) > 0,
        "review_reasons": review_reasons,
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


def compute_hilbert_envelope_spectrum(
    signal_arr: np.ndarray,
    sample_rate_hz: float,
    band_low_hz: float = 250.0,
    band_high_hz: Optional[float] = None,
) -> Tuple[List[float], List[float]]:
    """Apply bandpass filtering + Hilbert transform to demodulate modulated bearing impact frequencies."""
    n = len(signal_arr)
    nyquist = sample_rate_hz / 2.0
    high = min(nyquist * 0.92, band_high_hz or nyquist * 0.85)
    low = max(10.0, min(band_low_hz, high * 0.6))

    if high > low + 10.0 and n >= 64:
        b, a = butter(3, [low / nyquist, high / nyquist], btype="band")
        filtered = filtfilt(b, a, signal_arr)
    else:
        filtered = signal_arr - np.mean(signal_arr)

    envelope = np.abs(hilbert(filtered))
    envelope = envelope - np.mean(envelope)
    win = np.hanning(n)
    fft_env = np.fft.rfft(envelope * win)
    num_bins = len(fft_env) - 1
    res_hz = sample_rate_hz / n

    freqs = [0.0] + [round(i * res_hz, 2) for i in range(1, num_bins)]
    amps = [round(float(np.abs(fft_env[0])) / n, 4)] + [
        round((float(np.abs(fft_env[i])) * 4.0) / n, 4)
        for i in range(1, num_bins)
    ]
    return freqs, amps


def analyze_fft_waveform(
    signal: List[float],
    sample_rate_hz: float = 2048.0,
    rpm: float = 1800.0,
    amplitude_alarm_threshold: float = 2.5,
    envelope_band_low_hz: float = 250.0,
) -> Dict[str, Any]:
    """Compute Hanning-windowed FFT, Hilbert envelope spectrum, order tracking, and ISO 10816 diagnosis."""
    if len(signal) < 64:
        raise ValueError("Vibration signal requires at least 64 samples for FFT analysis.")
    if sample_rate_hz <= 0 or rpm <= 0 or amplitude_alarm_threshold <= 0:
        raise ValueError("sample_rate_hz, rpm, and amplitude_alarm_threshold must be positive.")

    n = 1
    while n * 2 <= len(signal):
        n *= 2

    sig_arr = np.asarray(signal[:n], dtype=float)
    hanning_scale = 2.0
    win = np.hanning(n)
    fft_vals = np.fft.rfft(sig_arr * win)
    num_bins = len(fft_vals) - 1
    resolution_hz = sample_rate_hz / n

    frequencies = [0.0] + [round(i * resolution_hz, 2) for i in range(1, num_bins)]
    amplitudes = [round(float(np.abs(fft_vals[0])) / n, 4)] + [
        round((float(np.abs(fft_vals[i])) * 2.0 * hanning_scale) / n, 4)
        for i in range(1, num_bins)
    ]

    # Hilbert envelope spectrum for modulated impact faults
    env_freqs, env_amps = compute_hilbert_envelope_spectrum(
        sig_arr, sample_rate_hz=sample_rate_hz, band_low_hz=envelope_band_low_hz
    )

    overall_rms = round(math.sqrt(sum(a * a for a in amplitudes) / 2.0), 3)
    fault_freqs = compute_bearing_fault_frequencies(rpm=rpm)
    shaft_hz = rpm / 60.0

    def extract_peaks(freqs: List[float], amps: List[float], min_prom: float) -> List[Dict[str, float]]:
        out = []
        for i in range(1, len(amps) - 1):
            if amps[i] > amps[i - 1] and amps[i] > amps[i + 1] and amps[i] >= min_prom:
                out.append(
                    {
                        "frequencyHz": freqs[i],
                        "order": round(freqs[i] / shaft_hz, 2),
                        "amplitude": amps[i],
                    }
                )
        out.sort(key=lambda p: p["amplitude"], reverse=True)
        return out

    min_prominence = amplitude_alarm_threshold * 0.25
    peaks = extract_peaks(frequencies, amplitudes, min_prominence)
    env_peaks = extract_peaks(env_freqs, env_amps, amplitude_alarm_threshold * 0.15)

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
        direct = next((p for p in peaks if abs(p["frequencyHz"] - target_freq) <= freq_tolerance), None)
        envelope = next((p for p in env_peaks if abs(p["frequencyHz"] - target_freq) <= freq_tolerance), None)

        matched = direct
        source = "direct_fft"
        if envelope and (not matched or envelope["amplitude"] > matched["amplitude"]):
            matched = envelope
            source = "hilbert_envelope"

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
                    "shaftOrder": matched["order"],
                    "amplitude": matched["amplitude"],
                    "detectionMethod": source,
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
        "shaftFrequencyHz": round(shaft_hz, 2),
        "fftSize": n,
        "spectralResolutionHz": round(resolution_hz, 4),
        "faultFrequencies": fault_freqs,
        "prominentPeaks": peaks[:5],
        "envelopePeaks": env_peaks[:5],
        "anomalies": anomalies,
        "recommendedAction": rec,
    }
