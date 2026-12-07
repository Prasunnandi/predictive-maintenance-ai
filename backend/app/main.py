"""FastAPI application for Predictive Maintenance AI, MLOps, CMMS, and Real-Time Telemetry."""

from __future__ import annotations

import asyncio
import json
import time
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field

from app.ml_engine import (
    get_ai4i_artifact,
    get_cmapss_artifact,
    get_fd002_regime_artifact,
    load_ims_bearing_summary,
    normalize_by_operating_regime,
    optimize_maintenance_window,
    predict_ai4i_failure,
    predict_cmapss_engine,
)
from app.observability import ObservabilityManager
from app.prognostics import analyze_fft_waveform, compute_rul_prediction
from app.security import (
    ActorContext,
    SlidingWindowRateLimiter,
    enforce_write_allowed,
    is_readonly_mode,
    issue_jwt_token,
    resolve_actor,
    verify_hmac_signature,
)
from app.storage import StorageManager

app = FastAPI(
    title="Predictive Maintenance AI & Asset Health Platform",
    description="Industrial IoT Remaining Useful Life (RUL), Conformal ML, CMMS & MCP Engine",
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

storage = StorageManager()
obs = ObservabilityManager()
rate_limiter = SlidingWindowRateLimiter(max_requests=500, window_seconds=60)


@app.middleware("http")
async def observability_middleware(request: Request, call_next):
    trace_id = obs.start_trace_id()
    client_ip = request.client.host if request.client else "local"
    rate_limiter.check(client_ip)
    start = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    obs.record_request(request.method, request.url.path, response.status_code, elapsed_ms)
    response.headers["X-Trace-Id"] = trace_id
    return response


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


class SensorInput(BaseModel):
    temperature_c: float = Field(..., ge=-50.0, le=1500.0)
    vibration_rms_g: float = Field(..., ge=0.0, le=100.0)
    bearing_pressure_bar: float = Field(..., ge=0.0, le=500.0)
    acoustic_emission_db: float = Field(..., ge=0.0, le=200.0)
    oil_contamination_ppm: float = Field(..., ge=0.0, le=10000.0)
    asset_type: Optional[str] = None
    asset_id: Optional[str] = None


class CmapssPredictInput(BaseModel):
    cycle: int = Field(..., ge=1, le=2000)
    sensors: Dict[str, float]
    recent_history: Optional[List[Dict[str, float]]] = None


class Ai4iPredictInput(BaseModel):
    machine_type: str = Field(default="M", pattern="^[LMHlmh]$")
    air_temp_k: float = Field(..., ge=250.0, le=400.0)
    process_temp_k: float = Field(..., ge=250.0, le=450.0)
    rotational_speed_rpm: float = Field(..., ge=100.0, le=10000.0)
    torque_nm: float = Field(..., ge=0.0, le=200.0)
    tool_wear_min: float = Field(..., ge=0.0, le=500.0)


class RegimeNormalizeInput(BaseModel):
    op_setting_1: float
    op_setting_2: float
    op_setting_3: float
    sensors: Dict[str, float]


class MaintenanceOptimizeInput(BaseModel):
    p10_rul_hours: float = Field(..., ge=1.0)
    p50_rul_hours: float = Field(..., ge=1.0)
    p90_rul_hours: float = Field(..., ge=1.0)
    planned_cost: float = Field(default=1200.0, gt=0.0)
    unplanned_cost: float = Field(default=18500.0, gt=0.0)
    lead_time_hours: float = Field(default=12.0, ge=0.0)


class FftInput(BaseModel):
    signal: List[float] = Field(..., min_length=64, max_length=16384)
    sample_rate_hz: float = Field(default=2048.0, gt=0.0, le=100000.0)
    rpm: float = Field(default=1800.0, gt=0.0, le=60000.0)
    amplitude_alarm_threshold: float = Field(default=2.5, gt=0.0, le=100.0)
    envelope_band_low_hz: float = Field(default=250.0, gt=10.0, le=20000.0)


class TelemetryIngestInput(BaseModel):
    asset_id: str
    temperature_c: float = Field(..., ge=-50.0, le=1500.0)
    vibration_rms_g: float = Field(..., ge=0.0, le=100.0)
    bearing_pressure_bar: float = Field(..., ge=0.0, le=500.0)
    acoustic_emission_db: float = Field(..., ge=0.0, le=200.0)
    oil_contamination_ppm: float = Field(..., ge=0.0, le=10000.0)
    seq: Optional[int] = Field(default=None, ge=1)
    site_id: str = "PLANT-MIDWEST-03"


class MqttIngestInput(BaseModel):
    topic: str
    payload: str


class WorkOrderCreateInput(BaseModel):
    asset_id: str
    description: str = Field(..., min_length=3, max_length=200)
    worktype: str = Field(default="CM", pattern="^(CM|PM|EM|PdM|CAL|INSP|GEN)$")
    priority: int = Field(default=3, ge=1, le=5)
    site_id: str = "PLANT-MIDWEST-03"
    requires_human_review: bool = False
    review_reasons: List[str] = Field(default_factory=list)
    cooldown_minutes: int = Field(default=30, ge=0, le=1440)
    failure_code: Optional[str] = None


class WorkOrderCloseInput(BaseModel):
    resolution_feedback: str = Field(..., pattern="^(CONFIRMED_FAULT|FALSE_ALARM|SENSOR_CALIBRATION)$")
    human_correction_sec: float = Field(default=30.0, ge=0.0, le=86400.0)
    failure_code: Optional[str] = None
    resolution_notes: Optional[str] = None


class TokenRequestInput(BaseModel):
    actor_id: str = Field(..., min_length=2, max_length=64)
    role: str = Field(..., pattern="^(operator|reliability_engineer|admin|agent)$")


@app.get("/health")
def health_check() -> Dict[str, Any]:
    return {
        "status": "healthy",
        "engine": "Predictive Maintenance AI & RUL Forecaster",
        "model_version": "v2.0-conformal-mlops",
        "readonly_mode": is_readonly_mode(),
        "storage": "sqlite-wal",
    }


@app.get("/metrics", response_class=PlainTextResponse)
def prometheus_metrics() -> str:
    return obs.render_prometheus()


@app.get("/api/v1/observability/summary")
def observability_summary() -> Dict[str, Any]:
    return {
        "metrics": obs.get_summary(),
        "audit_logs": storage.get_audit_logs(limit=25),
        "model_registry": storage.list_model_versions(),
    }


@app.post("/api/v1/auth/token")
def create_auth_token(req: TokenRequestInput) -> Dict[str, str]:
    token = issue_jwt_token(actor_id=req.actor_id, role=req.role)
    return {"access_token": token, "token_type": "bearer", "role": req.role}


@app.get("/api/v1/telemetry/summary")
def get_summary() -> Dict[str, Any]:
    assets = storage.list_assets()
    total = len(assets)
    critical = sum(1 for a in assets if a["maintenance_status"] == "CRITICAL_ALERT")
    warning = sum(1 for a in assets if a["maintenance_status"] == "DEGRADED_WARNING")
    nominal = sum(1 for a in assets if a["maintenance_status"] == "HEALTHY_NOMINAL")
    sensor_faults = sum(1 for a in assets if a["maintenance_status"] == "SENSOR_FAULT_SUSPECTED")
    avg_rul = round(sum(a["estimated_rul_hours"] for a in assets) / total, 1) if total else 0.0

    return {
        "total_monitored_assets": total,
        "critical_alerts_count": critical,
        "warning_degraded_count": warning,
        "healthy_nominal_count": nominal,
        "sensor_faults_count": sensor_faults,
        "fleet_average_rul_hours": avg_rul,
        "workorder_kpis": storage.get_feedback_kpis(),
    }


@app.get("/api/v1/assets")
def list_assets() -> List[Dict[str, Any]]:
    return storage.list_assets()


@app.get("/api/v1/assets/{asset_id}")
def get_asset(asset_id: str) -> Dict[str, Any]:
    asset = storage.get_asset(asset_id)
    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found")
    return asset


@app.get("/api/v1/assets/{asset_id}/aggregates")
def get_asset_aggregates(asset_id: str, limit: int = Query(default=24, ge=1, le=200)) -> Dict[str, Any]:
    asset = storage.get_asset(asset_id)
    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found")
    return {"asset_id": asset["asset_id"], "buckets": storage.get_telemetry_aggregates(asset["asset_id"], limit=limit)}


@app.post("/api/v1/predict")
def predict_rul(data: SensorInput) -> Dict[str, Any]:
    recent = storage.get_recent_window(data.asset_id, limit=10) if data.asset_id else None
    result = compute_rul_prediction(
        temperature_c=data.temperature_c,
        vibration_rms_g=data.vibration_rms_g,
        bearing_pressure_bar=data.bearing_pressure_bar,
        acoustic_emission_db=data.acoustic_emission_db,
        oil_contamination_ppm=data.oil_contamination_ppm,
        asset_type=data.asset_type,
        asset_id=data.asset_id,
        recent_series=recent,
    )
    obs.record_prediction(
        status=result["maintenance_status"],
        temperature_c=data.temperature_c,
        vibration_rms_g=data.vibration_rms_g,
        sensor_fault=result["sensor_fault_suspected"],
    )
    return result


@app.post("/api/v1/predict/cmapss")
def predict_cmapss_endpoint(payload: CmapssPredictInput) -> Dict[str, Any]:
    return predict_cmapss_engine(
        cycle=payload.cycle,
        sensors=payload.sensors,
        recent_history=payload.recent_history,
    )


@app.get("/api/v1/model/metrics")
def get_model_metrics() -> Dict[str, Any]:
    cmapss = get_cmapss_artifact()
    ai4i = get_ai4i_artifact()
    fd002 = get_fd002_regime_artifact()

    model_ver = f"cmapss-hgbr-{cmapss.dataset_hash}"
    storage.register_model_version(model_ver, cmapss.dataset_hash, cmapss.metrics)

    return {
        "cmapss_fd001": cmapss.metrics,
        "feature_importances": cmapss.feature_importances,
        "ai4i_2020": ai4i.metrics,
        "cmapss_fd002_regimes": {
            "n_regimes": fd002.n_regimes,
            "train_rows": fd002.train_rows,
            "kmeans_inertia": fd002.silhouette_approx_inertia,
        },
        "ims_bearings": load_ims_bearing_summary(),
    }


@app.post("/api/v1/predict/ai4i")
def predict_ai4i_endpoint(payload: Ai4iPredictInput) -> Dict[str, Any]:
    return predict_ai4i_failure(
        machine_type=payload.machine_type,
        air_temp_k=payload.air_temp_k,
        process_temp_k=payload.process_temp_k,
        rotational_speed_rpm=payload.rotational_speed_rpm,
        torque_nm=payload.torque_nm,
        tool_wear_min=payload.tool_wear_min,
    )


@app.post("/api/v1/regimes/normalize")
def normalize_regime_endpoint(payload: RegimeNormalizeInput) -> Dict[str, Any]:
    return normalize_by_operating_regime(
        (payload.op_setting_1, payload.op_setting_2, payload.op_setting_3),
        payload.sensors,
    )


@app.post("/api/v1/optimize/maintenance")
def optimize_maintenance_endpoint(payload: MaintenanceOptimizeInput) -> Dict[str, Any]:
    return optimize_maintenance_window(
        p10_rul_hours=payload.p10_rul_hours,
        p50_rul_hours=payload.p50_rul_hours,
        p90_rul_hours=payload.p90_rul_hours,
        planned_cost=payload.planned_cost,
        unplanned_cost=payload.unplanned_cost,
        lead_time_hours=payload.lead_time_hours,
    )


@app.get("/api/v1/analytics/survival")
def get_fleet_survival() -> Dict[str, Any]:
    cmapss = get_cmapss_artifact()
    return {
        "cohort": "NASA C-MAPSS FD001 Turbofan Fleet (100 Run-to-Failure Units)",
        "median_lifetime_cycles": sorted(cmapss.unit_lifetimes)[len(cmapss.unit_lifetimes) // 2],
        "min_lifetime_cycles": min(cmapss.unit_lifetimes),
        "max_lifetime_cycles": max(cmapss.unit_lifetimes),
        "kaplan_meier_curve": cmapss.survival_curve,
        "ims_bearings": load_ims_bearing_summary(),
    }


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
            envelope_band_low_hz=payload.envelope_band_low_hz,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/v1/telemetry/ingest")
async def ingest_telemetry_endpoint(
    request: Request,
    payload: TelemetryIngestInput,
    verify_hmac: bool = Query(default=False),
    x_telemetry_signature: Optional[str] = Header(default=None),
    actor: ActorContext = Depends(resolve_actor),
) -> Dict[str, Any]:
    enforce_write_allowed(actor)
    if verify_hmac:
        raw_bytes = await request.body()
        if not verify_hmac_signature(raw_bytes, x_telemetry_signature):
            raise HTTPException(status_code=401, detail="Invalid X-Telemetry-Signature HMAC")

    asset = storage.get_asset(payload.asset_id)
    if not asset:
        raise HTTPException(status_code=404, detail=f"Asset not found: {payload.asset_id}")

    recent = storage.get_recent_window(asset["asset_id"], limit=10) + [payload.model_dump()]
    prediction = compute_rul_prediction(
        temperature_c=payload.temperature_c,
        vibration_rms_g=payload.vibration_rms_g,
        bearing_pressure_bar=payload.bearing_pressure_bar,
        acoustic_emission_db=payload.acoustic_emission_db,
        oil_contamination_ppm=payload.oil_contamination_ppm,
        asset_type=asset["asset_type"],
        asset_id=asset["asset_id"],
        recent_series=recent,
    )
    obs.record_prediction(
        status=prediction["maintenance_status"],
        temperature_c=payload.temperature_c,
        vibration_rms_g=payload.vibration_rms_g,
        sensor_fault=prediction["sensor_fault_suspected"],
    )
    ingested = storage.ingest_telemetry(
        asset_id=asset["asset_id"],
        temperature_c=payload.temperature_c,
        vibration_rms_g=payload.vibration_rms_g,
        bearing_pressure_bar=payload.bearing_pressure_bar,
        acoustic_emission_db=payload.acoustic_emission_db,
        oil_contamination_ppm=payload.oil_contamination_ppm,
        prediction=prediction,
        site_id=payload.site_id,
        seq=payload.seq,
        source="api",
    )
    storage.record_audit(
        actor_id=actor.actor_id,
        actor_role=actor.role,
        action="telemetry_ingest",
        target=asset["asset_id"],
        details={"seq": payload.seq, "status": prediction["maintenance_status"]},
        trace_id=request.headers.get("X-Trace-Id"),
    )
    return ingested


@app.post("/api/v1/telemetry/mqtt")
def ingest_mqtt_endpoint(
    frame: MqttIngestInput,
    actor: ActorContext = Depends(resolve_actor),
) -> Dict[str, Any]:
    enforce_write_allowed(actor)
    parsed_topic = storage.parse_mqtt_topic(frame.topic)
    if not parsed_topic:
        dlq_id = storage.push_dlq(frame.topic, frame.payload, "Invalid MQTT topic format (expected plant/{site}/{asset_id}/telemetry)")
        obs.record_dlq()
        return {"accepted": False, "dlq_id": dlq_id, "reason": "Invalid MQTT topic"}

    try:
        data = json.loads(frame.payload)
        parsed_input = TelemetryIngestInput(
            asset_id=parsed_topic["asset_id"],
            site_id=parsed_topic["site"],
            temperature_c=float(data["temperature_c"]),
            vibration_rms_g=float(data["vibration_rms_g"]),
            bearing_pressure_bar=float(data["bearing_pressure_bar"]),
            acoustic_emission_db=float(data["acoustic_emission_db"]),
            oil_contamination_ppm=float(data["oil_contamination_ppm"]),
            seq=data.get("seq"),
        )
    except Exception as exc:
        dlq_id = storage.push_dlq(frame.topic, frame.payload, f"Malformed MQTT payload: {exc}")
        obs.record_dlq()
        return {"accepted": False, "dlq_id": dlq_id, "reason": str(exc)}

    asset = storage.get_asset(parsed_input.asset_id)
    if not asset:
        dlq_id = storage.push_dlq(frame.topic, frame.payload, f"Unknown asset {parsed_input.asset_id}")
        obs.record_dlq()
        return {"accepted": False, "dlq_id": dlq_id, "reason": "Unknown asset"}

    recent = storage.get_recent_window(asset["asset_id"], limit=10) + [parsed_input.model_dump()]
    pred = compute_rul_prediction(
        temperature_c=parsed_input.temperature_c,
        vibration_rms_g=parsed_input.vibration_rms_g,
        bearing_pressure_bar=parsed_input.bearing_pressure_bar,
        acoustic_emission_db=parsed_input.acoustic_emission_db,
        oil_contamination_ppm=parsed_input.oil_contamination_ppm,
        asset_type=asset["asset_type"],
        asset_id=asset["asset_id"],
        recent_series=recent,
    )
    res = storage.ingest_telemetry(
        asset_id=asset["asset_id"],
        temperature_c=parsed_input.temperature_c,
        vibration_rms_g=parsed_input.vibration_rms_g,
        bearing_pressure_bar=parsed_input.bearing_pressure_bar,
        acoustic_emission_db=parsed_input.acoustic_emission_db,
        oil_contamination_ppm=parsed_input.oil_contamination_ppm,
        prediction=pred,
        site_id=parsed_input.site_id,
        seq=parsed_input.seq,
        source="mqtt",
    )
    return {"accepted": True, **res}


@app.get("/api/v1/telemetry/dlq")
def list_dlq(limit: int = Query(default=30, ge=1, le=200)) -> List[Dict[str, Any]]:
    return storage.get_dlq(limit=limit)


@app.get("/api/v1/telemetry/stream/{asset_id}")
async def sse_telemetry_stream(
    asset_id: str,
    max_events: int = Query(default=0, ge=0, le=100),
    interval_ms: int = Query(default=800, ge=50, le=5000),
):
    asset = storage.get_asset(asset_id)
    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found")

    async def event_gen():
        sent = 0
        while True:
            current = storage.get_asset(asset["asset_id"]) or asset
            window = storage.get_recent_window(asset["asset_id"], limit=1)
            latest = window[-1] if window else {}
            payload = {
                "asset_id": current["asset_id"],
                "timestamp": latest.get("recorded_at", current["updated_at"]),
                "vibration_rms_g": current["vibration_rms_g"],
                "temperature_c": current["temperature_c"],
                "bearing_pressure_bar": current["bearing_pressure_bar"],
                "acoustic_emission_db": current["acoustic_emission_db"],
                "estimated_rul_hours": current["estimated_rul_hours"],
                "maintenance_status": current["maintenance_status"],
            }
            yield f"data: {json.dumps(payload)}\n\n"
            sent += 1
            if max_events > 0 and sent >= max_events:
                break
            await asyncio.sleep(interval_ms / 1000.0)

    return StreamingResponse(event_gen(), media_type="text/event-stream")


@app.websocket("/ws/telemetry/{asset_id}")
async def ws_telemetry_stream(websocket: WebSocket, asset_id: str):
    asset = storage.get_asset(asset_id)
    if not asset:
        await websocket.close(code=1008)
        return
    await websocket.accept()
    try:
        while True:
            current = storage.get_asset(asset["asset_id"]) or asset
            await websocket.send_json(
                {
                    "asset_id": current["asset_id"],
                    "vibration_rms_g": current["vibration_rms_g"],
                    "temperature_c": current["temperature_c"],
                    "bearing_pressure_bar": current["bearing_pressure_bar"],
                    "acoustic_emission_db": current["acoustic_emission_db"],
                    "estimated_rul_hours": current["estimated_rul_hours"],
                    "maintenance_status": current["maintenance_status"],
                }
            )
            await asyncio.sleep(1.0)
    except WebSocketDisconnect:
        return


@app.get("/api/v1/workorders")
def list_workorders_endpoint(
    status: Optional[str] = Query(default=None),
    asset_id: Optional[str] = Query(default=None),
) -> Dict[str, Any]:
    return {
        "workorders": storage.list_workorders(status=status, asset_id=asset_id),
        "kpis": storage.get_feedback_kpis(),
    }


@app.post("/api/v1/workorders")
def create_workorder_endpoint(
    payload: WorkOrderCreateInput,
    actor: ActorContext = Depends(resolve_actor),
) -> Dict[str, Any]:
    enforce_write_allowed(actor)
    asset = storage.get_asset(payload.asset_id)
    if not asset:
        raise HTTPException(status_code=404, detail=f"Asset not found: {payload.asset_id}")

    # Automatic human-review gating if asset has suspected sensor fault or critical priority
    requires_review = payload.requires_human_review or payload.priority == 1 or asset["maintenance_status"] == "SENSOR_FAULT_SUSPECTED"
    reasons = list(payload.review_reasons)
    if asset["maintenance_status"] == "SENSOR_FAULT_SUSPECTED" and not reasons:
        reasons.append("Sensor fault suspected on latest asset telemetry")
    if payload.priority == 1 and "Priority-1 emergency escalation requires Reliability Engineer approval" not in reasons:
        reasons.append("Priority-1 emergency escalation requires Reliability Engineer approval")

    created = storage.create_workorder(
        asset_id=asset["asset_id"],
        description=payload.description,
        worktype=payload.worktype,
        priority=payload.priority,
        site_id=payload.site_id,
        requires_human_review=requires_review,
        review_reasons=reasons,
        created_by=actor.actor_id,
        cooldown_minutes=payload.cooldown_minutes,
        failure_code=payload.failure_code,
    )
    storage.record_audit(
        actor_id=actor.actor_id,
        actor_role=actor.role,
        action="workorder_create",
        target=created["workorder"]["wonum"],
        details={"deduplicated": created["deduplicated"], "status": created["workorder"]["status"]},
    )
    return created


@app.post("/api/v1/workorders/{wonum}/approve")
def approve_workorder_endpoint(
    wonum: str,
    actor: ActorContext = Depends(resolve_actor),
) -> Dict[str, Any]:
    enforce_write_allowed(actor)
    try:
        wo = storage.approve_workorder(wonum, actor_id=actor.actor_id, actor_role=actor.role)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        storage.record_audit(
            actor_id=actor.actor_id,
            actor_role=actor.role,
            action="workorder_approve_blocked",
            target=wonum,
            details={"reason": str(exc)},
        )
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    storage.record_audit(
        actor_id=actor.actor_id,
        actor_role=actor.role,
        action="workorder_approve",
        target=wonum,
        details={"new_status": wo["status"]},
    )
    return wo


@app.post("/api/v1/workorders/{wonum}/close")
def close_workorder_endpoint(
    wonum: str,
    payload: WorkOrderCloseInput,
    actor: ActorContext = Depends(resolve_actor),
) -> Dict[str, Any]:
    enforce_write_allowed(actor)
    try:
        wo = storage.close_workorder(
            wonum,
            resolution_feedback=payload.resolution_feedback,
            human_correction_sec=payload.human_correction_sec,
            failure_code=payload.failure_code,
            resolution_notes=payload.resolution_notes,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    storage.record_audit(
        actor_id=actor.actor_id,
        actor_role=actor.role,
        action="workorder_close",
        target=wonum,
        details={"feedback": payload.resolution_feedback, "correction_sec": payload.human_correction_sec},
    )
    return {"workorder": wo, "kpis": storage.get_feedback_kpis()}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
