"""FastAPI application for Predictive Maintenance AI & Asset Health Platform."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from app.prognostics import analyze_fft_waveform, compute_rul_prediction

app = FastAPI(
    title="Predictive Maintenance AI & Asset Health Platform",
    description="Industrial IoT Remaining Useful Life (RUL) & Degradation Forecasting Engine",
    version="1.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _locate_data_file(filename: str) -> Path:
    candidates = [
        Path(__file__).resolve().parents[2] / "data" / filename,
        Path(__file__).resolve().parents[1] / "data" / filename,
        Path.cwd() / "data" / filename,
    ]
    for path in candidates:
        if path.is_file():
            return path
    raise FileNotFoundError(f"Could not locate dataset file: {filename}")


@lru_cache(maxsize=1)
def load_cmapss_dataset() -> Dict[str, Any]:
    data_path = _locate_data_file("nasa_turbofan_c_mapss.json")
    with data_path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


# Simulated in-memory asset database based on NASA C-MAPSS Kaggle Benchmark
ASSET_DATABASE: List[Dict[str, Any]] = [
    {
        "asset_id": "ASSET-CNC-101",
        "asset_type": "5-Axis CNC Milling Spindle",
        "location": "Factory Floor 2 - Precision Machining Bay",
        "operational_hours": 4820,
        "cycles_completed": 1240,
        "temperature_c": 89.4,
        "vibration_rms_g": 4.82,
        "bearing_pressure_bar": 14.2,
        "acoustic_emission_db": 78.5,
        "oil_contamination_ppm": 42,
        "estimated_rul_hours": 48,
        "failure_probability_pct": 87.4,
        "maintenance_status": "CRITICAL_ALERT",
        "anomalous_feature": "vibration_rms_g",
        "recommended_action": "Emergency Spindle Bearing Replacement Required within 48h",
        "telemetry_history": [
            {"hour": -24, "vibration": 3.1, "temp": 78.0, "rul": 120},
            {"hour": -18, "vibration": 3.6, "temp": 81.5, "rul": 95},
            {"hour": -12, "vibration": 4.1, "temp": 84.8, "rul": 74},
            {"hour": -6, "vibration": 4.5, "temp": 87.2, "rul": 60},
            {"hour": 0, "vibration": 4.82, "temp": 89.4, "rul": 48},
        ],
    },
    {
        "asset_id": "ASSET-TURBINE-04",
        "asset_type": "Industrial Gas Turbofan Unit 4",
        "location": "Power Generation Station East",
        "operational_hours": 12450,
        "cycles_completed": 3810,
        "temperature_c": 142.1,
        "vibration_rms_g": 2.15,
        "bearing_pressure_bar": 28.6,
        "acoustic_emission_db": 62.0,
        "oil_contamination_ppm": 18,
        "estimated_rul_hours": 310,
        "failure_probability_pct": 24.1,
        "maintenance_status": "DEGRADED_WARNING",
        "anomalous_feature": "temperature_c",
        "recommended_action": "Schedule Thermal Heat Shield Inspection in Next Cycle",
        "telemetry_history": [
            {"hour": -24, "vibration": 1.9, "temp": 136.0, "rul": 380},
            {"hour": -18, "vibration": 2.0, "temp": 138.2, "rul": 360},
            {"hour": -12, "vibration": 2.05, "temp": 139.8, "rul": 340},
            {"hour": -6, "vibration": 2.10, "temp": 141.0, "rul": 325},
            {"hour": 0, "vibration": 2.15, "temp": 142.1, "rul": 310},
        ],
    },
    {
        "asset_id": "ASSET-PUMP-209",
        "asset_type": "High-Pressure Hydraulic Feed Pump",
        "location": "Chemical Synthesis Reactor 3",
        "operational_hours": 8120,
        "cycles_completed": 2900,
        "temperature_c": 64.2,
        "vibration_rms_g": 1.20,
        "bearing_pressure_bar": 18.0,
        "acoustic_emission_db": 45.2,
        "oil_contamination_ppm": 8,
        "estimated_rul_hours": 1240,
        "failure_probability_pct": 4.2,
        "maintenance_status": "HEALTHY_NOMINAL",
        "anomalous_feature": "none",
        "recommended_action": "Routine Lubrication Top-up at 1500h",
        "telemetry_history": [
            {"hour": -24, "vibration": 1.18, "temp": 63.8, "rul": 1264},
            {"hour": -18, "vibration": 1.19, "temp": 64.0, "rul": 1258},
            {"hour": -12, "vibration": 1.20, "temp": 64.1, "rul": 1252},
            {"hour": -6, "vibration": 1.20, "temp": 64.1, "rul": 1246},
            {"hour": 0, "vibration": 1.20, "temp": 64.2, "rul": 1240},
        ],
    },
    {
        "asset_id": "ASSET-COMP-88",
        "asset_type": "Centrifugal Gas Compressor",
        "location": "Cryogenic Separation Line 1",
        "operational_hours": 9640,
        "cycles_completed": 3120,
        "temperature_c": 108.5,
        "vibration_rms_g": 3.95,
        "bearing_pressure_bar": 22.4,
        "acoustic_emission_db": 81.4,
        "oil_contamination_ppm": 56,
        "estimated_rul_hours": 84,
        "failure_probability_pct": 79.2,
        "maintenance_status": "CRITICAL_ALERT",
        "anomalous_feature": "acoustic_emission_db",
        "recommended_action": "Replace Compressor Seal & Check Impeller Imbalance",
        "telemetry_history": [
            {"hour": -24, "vibration": 3.2, "temp": 99.0, "rul": 160},
            {"hour": -18, "vibration": 3.4, "temp": 102.5, "rul": 138},
            {"hour": -12, "vibration": 3.6, "temp": 104.8, "rul": 115},
            {"hour": -6, "vibration": 3.8, "temp": 106.5, "rul": 98},
            {"hour": 0, "vibration": 3.95, "temp": 108.5, "rul": 84},
        ],
    },
    {
        "asset_id": "ASSET-MOTOR-55",
        "asset_type": "Heavy Induction Drive Motor 250kW",
        "location": "Automated Rolling Mill B",
        "operational_hours": 3400,
        "cycles_completed": 950,
        "temperature_c": 58.0,
        "vibration_rms_g": 0.92,
        "bearing_pressure_bar": 12.5,
        "acoustic_emission_db": 41.0,
        "oil_contamination_ppm": 6,
        "estimated_rul_hours": 2400,
        "failure_probability_pct": 2.1,
        "maintenance_status": "HEALTHY_NOMINAL",
        "anomalous_feature": "none",
        "recommended_action": "Normal Operating Parameter; Continue Telemetry Monitoring",
        "telemetry_history": [
            {"hour": -24, "vibration": 0.91, "temp": 57.5, "rul": 2424},
            {"hour": -18, "vibration": 0.91, "temp": 57.8, "rul": 2418},
            {"hour": -12, "vibration": 0.92, "temp": 57.9, "rul": 2412},
            {"hour": -6, "vibration": 0.92, "temp": 58.0, "rul": 2406},
            {"hour": 0, "vibration": 0.92, "temp": 58.0, "rul": 2400},
        ],
    },
]


class SensorInput(BaseModel):
    temperature_c: float = Field(..., ge=-50.0, le=1500.0)
    vibration_rms_g: float = Field(..., ge=0.0, le=100.0)
    bearing_pressure_bar: float = Field(..., ge=0.0, le=500.0)
    acoustic_emission_db: float = Field(..., ge=0.0, le=200.0)
    oil_contamination_ppm: float = Field(..., ge=0.0, le=10000.0)
    asset_type: Optional[str] = None
    asset_id: Optional[str] = None


class FftInput(BaseModel):
    signal: List[float] = Field(..., min_length=64, max_length=16384)
    sample_rate_hz: float = Field(default=2048.0, gt=0.0, le=100000.0)
    rpm: float = Field(default=1800.0, gt=0.0, le=60000.0)
    amplitude_alarm_threshold: float = Field(default=2.5, gt=0.0, le=100.0)


@app.get("/health")
def health_check() -> Dict[str, str]:
    return {
        "status": "healthy",
        "engine": "Predictive Maintenance AI & RUL Forecaster",
        "model_version": "v2.5-c-mapss-calibrated",
    }


@app.get("/api/v1/telemetry/summary")
def get_summary() -> Dict[str, Any]:
    total = len(ASSET_DATABASE)
    critical = sum(1 for a in ASSET_DATABASE if a["maintenance_status"] == "CRITICAL_ALERT")
    warning = sum(1 for a in ASSET_DATABASE if a["maintenance_status"] == "DEGRADED_WARNING")
    nominal = sum(1 for a in ASSET_DATABASE if a["maintenance_status"] == "HEALTHY_NOMINAL")
    avg_rul = round(sum(a["estimated_rul_hours"] for a in ASSET_DATABASE) / total, 1)

    return {
        "total_monitored_assets": total,
        "critical_alerts_count": critical,
        "warning_degraded_count": warning,
        "healthy_nominal_count": nominal,
        "fleet_average_rul_hours": avg_rul,
    }


@app.get("/api/v1/assets")
def list_assets() -> List[Dict[str, Any]]:
    return ASSET_DATABASE


@app.get("/api/v1/assets/{asset_id}")
def get_asset(asset_id: str) -> Dict[str, Any]:
    asset = next((a for a in ASSET_DATABASE if a["asset_id"].upper() == asset_id.upper()), None)
    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found")
    return asset


@app.post("/api/v1/predict")
def predict_rul(data: SensorInput) -> Dict[str, Any]:
    return compute_rul_prediction(
        temperature_c=data.temperature_c,
        vibration_rms_g=data.vibration_rms_g,
        bearing_pressure_bar=data.bearing_pressure_bar,
        acoustic_emission_db=data.acoustic_emission_db,
        oil_contamination_ppm=data.oil_contamination_ppm,
        asset_type=data.asset_type,
        asset_id=data.asset_id,
    )


@app.get("/api/v1/datasets/cmapss")
def get_cmapss_telemetry(
    unit_number: Optional[int] = Query(default=None, ge=1),
    limit: int = Query(default=50, ge=1, le=500),
) -> Dict[str, Any]:
    dataset = load_cmapss_dataset()
    records = dataset.get("records", [])

    unit_summaries: List[Dict[str, Any]] = []
    by_unit: Dict[int, List[Dict[str, Any]]] = {}
    for rec in records:
        by_unit.setdefault(int(rec["unitNumber"]), []).append(rec)

    for unit_id in sorted(by_unit):
        unit_recs = by_unit[unit_id]
        last = unit_recs[-1]
        unit_summaries.append(
            {
                "unitNumber": unit_id,
                "totalCycles": len(unit_recs),
                "failureMode": last.get("failureMode"),
                "finalDegradationIndexPct": last.get("degradationIndexPct"),
                "finalHealthStatus": last.get("healthStatus"),
            }
        )

    if unit_number is not None:
        if unit_number not in by_unit:
            raise HTTPException(status_code=404, detail=f"C-MAPSS unit {unit_number} not found")
        filtered = by_unit[unit_number]
    else:
        filtered = records

    return {
        "dataset": dataset.get("dataset"),
        "subdataset": dataset.get("subdataset"),
        "totalEngines": dataset.get("totalEngines"),
        "totalCyclesRecorded": dataset.get("totalCyclesRecorded"),
        "units": unit_summaries,
        "returnedRecords": min(limit, len(filtered)),
        "records": filtered[-limit:],
    }


@app.post("/api/v1/signals/fft")
def analyze_vibration_fft(payload: FftInput) -> Dict[str, Any]:
    try:
        return analyze_fft_waveform(
            signal=payload.signal,
            sample_rate_hz=payload.sample_rate_hz,
            rpm=payload.rpm,
            amplitude_alarm_threshold=payload.amplitude_alarm_threshold,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
