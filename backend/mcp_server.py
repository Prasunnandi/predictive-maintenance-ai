"""AssetOpsBench-compatible stdio MCP server exposing Predictive Maintenance AI tools."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List

BACKEND_ROOT = Path(__file__).resolve().parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.ml_engine import get_cmapss_artifact, optimize_maintenance_window, predict_cmapss_engine
from app.prognostics import analyze_fft_waveform, compute_rul_prediction
from app.security import is_readonly_mode
from app.storage import StorageManager

storage = StorageManager()

READ_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "list_assets",
        "description": "List monitored industrial assets with current telemetry, RUL, and health status.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "get_asset",
        "description": "Retrieve detailed telemetry and history for a single industrial asset.",
        "inputSchema": {
            "type": "object",
            "properties": {"asset_id": {"type": "string"}},
            "required": ["asset_id"],
        },
    },
    {
        "name": "predict_rul",
        "description": "Run asset-class calibrated RUL prediction with sensor-fault isolation and review flags.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "temperature_c": {"type": "number"},
                "vibration_rms_g": {"type": "number"},
                "bearing_pressure_bar": {"type": "number"},
                "acoustic_emission_db": {"type": "number"},
                "oil_contamination_ppm": {"type": "number"},
                "asset_type": {"type": "string"},
                "asset_id": {"type": "string"},
            },
            "required": [
                "temperature_c",
                "vibration_rms_g",
                "bearing_pressure_bar",
                "acoustic_emission_db",
                "oil_contamination_ppm",
            ],
        },
    },
    {
        "name": "predict_cmapss_rul",
        "description": "Predict C-MAPSS turbofan RUL with conformal [p10, p90] bounds using the trained GroupKFold model.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "cycle": {"type": "integer"},
                "sensors": {"type": "object"},
            },
            "required": ["cycle", "sensors"],
        },
    },
    {
        "name": "analyze_fft",
        "description": "Run FFT + Hilbert envelope bearing defect diagnostics (BPFO, BPFI, BSF, FTF, ISO 10816).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "signal": {"type": "array", "items": {"type": "number"}},
                "sample_rate_hz": {"type": "number"},
                "rpm": {"type": "number"},
                "amplitude_alarm_threshold": {"type": "number"},
            },
            "required": ["signal"],
        },
    },
    {
        "name": "optimize_maintenance",
        "description": "Compute expected-cost optimal dispatch hour given conformal p10/p50/p90 RUL bounds.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "p10_rul_hours": {"type": "number"},
                "p50_rul_hours": {"type": "number"},
                "p90_rul_hours": {"type": "number"},
                "planned_cost": {"type": "number"},
                "unplanned_cost": {"type": "number"},
                "lead_time_hours": {"type": "number"},
            },
            "required": ["p10_rul_hours", "p50_rul_hours", "p90_rul_hours"],
        },
    },
    {
        "name": "list_work_orders",
        "description": "List CMMS work orders (Maximo-compatible schema) and feedback precision KPIs.",
        "inputSchema": {
            "type": "object",
            "properties": {"status": {"type": "string"}, "asset_id": {"type": "string"}},
        },
    },
    {
        "name": "get_model_metrics",
        "description": "Return engine-level GroupKFold CV metrics, held-out NASA scores, and feature importances.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]

WRITE_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "create_work_order",
        "description": "Draft a WAPPR CMMS work order (safety-gated; never auto-approved) with cooldown deduplication.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "asset_id": {"type": "string"},
                "description": {"type": "string"},
                "worktype": {"type": "string", "enum": ["CM", "PM", "EM", "PdM", "CAL", "INSP", "GEN"]},
                "priority": {"type": "integer", "minimum": 1, "maximum": 5},
                "requires_human_review": {"type": "boolean"},
            },
            "required": ["asset_id", "description"],
        },
    }
]


def available_tools() -> List[Dict[str, Any]]:
    return list(READ_TOOLS) if is_readonly_mode() else READ_TOOLS + WRITE_TOOLS


def dispatch_tool(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    if name == "list_assets":
        return {"assets": storage.list_assets()}
    if name == "get_asset":
        asset = storage.get_asset(args["asset_id"])
        if not asset:
            raise ValueError(f"Asset not found: {args['asset_id']}")
        return asset
    if name == "predict_rul":
        asset_id = args.get("asset_id")
        recent = storage.get_recent_window(asset_id, limit=10) if asset_id else None
        return compute_rul_prediction(
            temperature_c=float(args["temperature_c"]),
            vibration_rms_g=float(args["vibration_rms_g"]),
            bearing_pressure_bar=float(args["bearing_pressure_bar"]),
            acoustic_emission_db=float(args["acoustic_emission_db"]),
            oil_contamination_ppm=float(args["oil_contamination_ppm"]),
            asset_type=args.get("asset_type"),
            asset_id=asset_id,
            recent_series=recent,
        )
    if name == "predict_cmapss_rul":
        return predict_cmapss_engine(cycle=int(args["cycle"]), sensors=dict(args["sensors"]))
    if name == "analyze_fft":
        return analyze_fft_waveform(
            signal=list(args["signal"]),
            sample_rate_hz=float(args.get("sample_rate_hz", 2048.0)),
            rpm=float(args.get("rpm", 1800.0)),
            amplitude_alarm_threshold=float(args.get("amplitude_alarm_threshold", 2.5)),
        )
    if name == "optimize_maintenance":
        return optimize_maintenance_window(
            p10_rul_hours=float(args["p10_rul_hours"]),
            p50_rul_hours=float(args["p50_rul_hours"]),
            p90_rul_hours=float(args["p90_rul_hours"]),
            planned_cost=float(args.get("planned_cost", 1200.0)),
            unplanned_cost=float(args.get("unplanned_cost", 18500.0)),
            lead_time_hours=float(args.get("lead_time_hours", 12.0)),
        )
    if name == "list_work_orders":
        return {
            "workorders": storage.list_workorders(status=args.get("status"), asset_id=args.get("asset_id")),
            "kpis": storage.get_feedback_kpis(),
        }
    if name == "get_model_metrics":
        art = get_cmapss_artifact()
        return {"metrics": art.metrics, "feature_importances": art.feature_importances}
    if name == "create_work_order":
        if is_readonly_mode():
            raise PermissionError("AOB_READONLY=1 is active: create_work_order is disabled.")
        asset = storage.get_asset(args["asset_id"])
        if not asset:
            raise ValueError(f"Asset not found: {args['asset_id']}")
        prio = int(args.get("priority", 3))
        res = storage.create_workorder(
            asset_id=asset["asset_id"],
            description=str(args["description"]),
            worktype=str(args.get("worktype", "CM")),
            priority=prio,
            requires_human_review=bool(args.get("requires_human_review", False)) or prio == 1 or asset["maintenance_status"] == "SENSOR_FAULT_SUSPECTED",
            review_reasons=["Created by MCP agent; requires Reliability Engineer verification before APPR."],
            created_by="mcp-agent",
        )
        storage.record_audit(
            actor_id="mcp-agent",
            actor_role="agent",
            action="mcp_create_workorder",
            target=res["workorder"]["wonum"],
            details={"deduplicated": res["deduplicated"]},
        )
        return res
    raise KeyError(f"Unknown MCP tool: {name}")


def handle_jsonrpc(req: Dict[str, Any]) -> Dict[str, Any] | None:
    method = req.get("method")
    req_id = req.get("id")
    params = req.get("params") or {}

    if method == "notifications/initialized":
        return None
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "predictive-maintenance-ai-mcp", "version": "2.0.0"},
            },
        }
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": available_tools()}}
    if method == "tools/call":
        name = params.get("name", "")
        args = params.get("arguments") or {}
        try:
            output = dispatch_tool(name, args)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(output)}],
                    "isError": False,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps({"error": str(exc)})}],
                    "isError": True,
                },
            }
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def main() -> None:
    for line in sys.stdin:
        raw = line.strip()
        if not raw:
            continue
        try:
            req = json.loads(raw)
        except json.JSONDecodeError as exc:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(exc)}}
        else:
            resp = handle_jsonrpc(req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
