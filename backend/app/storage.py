"""SQLite WAL persistence, sliding-window cache, MQTT edge buffer/DLQ, and Maximo-compatible CMMS work orders."""

from __future__ import annotations

import contextlib
import json
import os
import re
import sqlite3
import threading
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Deque, Dict, Iterator, List, Optional

INITIAL_ASSETS: List[Dict[str, Any]] = [
    {
        "asset_id": "ASSET-CNC-101",
        "asset_type": "5-Axis CNC Milling Spindle",
        "site_id": "PLANT-MIDWEST-03",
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
        "site_id": "PLANT-MIDWEST-03",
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
        "site_id": "PLANT-MIDWEST-03",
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
        "site_id": "PLANT-MIDWEST-03",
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
        "site_id": "PLANT-MIDWEST-03",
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

MQTT_TOPIC_RE = re.compile(r"^plant/(?P<site>[^/]+)/(?P<asset_id>[^/]+)/telemetry$")


class SlidingWindowCache:
    """Optional Redis-backed sliding window cache with local ring-buffer fallback."""

    def __init__(self, maxlen: int = 100) -> None:
        self.maxlen = maxlen
        self._local: Dict[str, Deque[Dict[str, Any]]] = defaultdict(lambda: deque(maxlen=maxlen))
        self._redis = None
        redis_url = os.getenv("REDIS_URL")
        if redis_url:
            try:
                import redis  # type: ignore

                client = redis.Redis.from_url(redis_url, decode_responses=True, socket_connect_timeout=1.0)
                client.ping()
                self._redis = client
            except Exception:
                self._redis = None

    def push(self, asset_id: str, point: Dict[str, Any]) -> None:
        key = asset_id.upper()
        self._local[key].append(point)
        if self._redis is not None:
            try:
                rkey = f"predix:window:{key}"
                self._redis.rpush(rkey, json.dumps(point))
                self._redis.ltrim(rkey, -self.maxlen, -1)
            except Exception:
                pass

    def get(self, asset_id: str, limit: int = 30) -> List[Dict[str, Any]]:
        key = asset_id.upper()
        return list(self._local[key])[-limit:]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def default_db_path() -> Path:
    env_path = os.getenv("PREDIX_DB_PATH")
    if env_path:
        return Path(env_path)
    return Path(__file__).resolve().parents[2] / "data" / "predix.db"


class StorageManager:
    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = Path(db_path) if db_path else default_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.cache = SlidingWindowCache(maxlen=120)
        self._last_seq: Dict[str, int] = {}
        self._init_schema()
        self._seed_initial_data()

    @contextlib.contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS assets (
                    asset_id TEXT PRIMARY KEY,
                    asset_type TEXT NOT NULL,
                    site_id TEXT NOT NULL,
                    location TEXT NOT NULL,
                    operational_hours REAL NOT NULL,
                    cycles_completed INTEGER NOT NULL,
                    temperature_c REAL NOT NULL,
                    vibration_rms_g REAL NOT NULL,
                    bearing_pressure_bar REAL NOT NULL,
                    acoustic_emission_db REAL NOT NULL,
                    oil_contamination_ppm REAL NOT NULL,
                    estimated_rul_hours REAL NOT NULL,
                    failure_probability_pct REAL NOT NULL,
                    maintenance_status TEXT NOT NULL,
                    anomalous_feature TEXT NOT NULL,
                    recommended_action TEXT NOT NULL,
                    telemetry_history_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS telemetry_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    asset_id TEXT NOT NULL,
                    site_id TEXT NOT NULL,
                    seq INTEGER,
                    source TEXT NOT NULL,
                    recorded_at TEXT NOT NULL,
                    temperature_c REAL NOT NULL,
                    vibration_rms_g REAL NOT NULL,
                    bearing_pressure_bar REAL NOT NULL,
                    acoustic_emission_db REAL NOT NULL,
                    oil_contamination_ppm REAL NOT NULL,
                    estimated_rul_hours REAL,
                    failure_probability_pct REAL,
                    maintenance_status TEXT,
                    sequence_gap INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS telemetry_dlq (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    topic TEXT,
                    raw_payload TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS workorders (
                    wonum TEXT PRIMARY KEY,
                    siteid TEXT NOT NULL,
                    assetnum TEXT NOT NULL,
                    description TEXT NOT NULL,
                    worktype TEXT NOT NULL,
                    wopriority INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    requires_human_review INTEGER NOT NULL DEFAULT 0,
                    review_reasons_json TEXT NOT NULL DEFAULT '[]',
                    created_by TEXT NOT NULL,
                    approved_by TEXT,
                    failure_code TEXT,
                    resolution_feedback TEXT,
                    human_correction_sec REAL,
                    resolution_notes TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    actor_id TEXT NOT NULL,
                    actor_role TEXT NOT NULL,
                    action TEXT NOT NULL,
                    target TEXT NOT NULL,
                    trace_id TEXT,
                    details_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS model_registry (
                    model_version TEXT PRIMARY KEY,
                    dataset_hash TEXT NOT NULL,
                    metrics_json TEXT NOT NULL,
                    registered_at TEXT NOT NULL
                );
                """
            )

    def _seed_initial_data(self) -> None:
        with self._lock, self._connect() as conn:
            count = conn.execute("SELECT COUNT(*) FROM assets").fetchone()[0]
            if count == 0:
                now = utc_now_iso()
                for a in INITIAL_ASSETS:
                    conn.execute(
                        """
                        INSERT INTO assets (
                            asset_id, asset_type, site_id, location, operational_hours, cycles_completed,
                            temperature_c, vibration_rms_g, bearing_pressure_bar, acoustic_emission_db,
                            oil_contamination_ppm, estimated_rul_hours, failure_probability_pct,
                            maintenance_status, anomalous_feature, recommended_action, telemetry_history_json, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            a["asset_id"], a["asset_type"], a["site_id"], a["location"],
                            a["operational_hours"], a["cycles_completed"],
                            a["temperature_c"], a["vibration_rms_g"], a["bearing_pressure_bar"],
                            a["acoustic_emission_db"], a["oil_contamination_ppm"],
                            a["estimated_rul_hours"], a["failure_probability_pct"],
                            a["maintenance_status"], a["anomalous_feature"], a["recommended_action"],
                            json.dumps(a["telemetry_history"]), now,
                        ),
                    )
                    # Seed initial telemetry row for sliding window & time-bucket aggregates
                    conn.execute(
                        """
                        INSERT INTO telemetry_history (
                            asset_id, site_id, seq, source, recorded_at,
                            temperature_c, vibration_rms_g, bearing_pressure_bar,
                            acoustic_emission_db, oil_contamination_ppm,
                            estimated_rul_hours, failure_probability_pct, maintenance_status
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            a["asset_id"], a["site_id"], 1, "seed", now,
                            a["temperature_c"], a["vibration_rms_g"], a["bearing_pressure_bar"],
                            a["acoustic_emission_db"], a["oil_contamination_ppm"],
                            a["estimated_rul_hours"], a["failure_probability_pct"], a["maintenance_status"],
                        ),
                    )
                    self.cache.push(
                        a["asset_id"],
                        {
                            "recorded_at": now,
                            "temperature_c": a["temperature_c"],
                            "vibration_rms_g": a["vibration_rms_g"],
                            "bearing_pressure_bar": a["bearing_pressure_bar"],
                            "acoustic_emission_db": a["acoustic_emission_db"],
                            "oil_contamination_ppm": a["oil_contamination_ppm"],
                        },
                    )
            else:
                # Hydrate in-memory sliding cache from recent telemetry rows
                rows = conn.execute(
                    "SELECT * FROM telemetry_history ORDER BY id DESC LIMIT 100"
                ).fetchall()
                for row in reversed(rows):
                    self.cache.push(
                        row["asset_id"],
                        {
                            "recorded_at": row["recorded_at"],
                            "temperature_c": row["temperature_c"],
                            "vibration_rms_g": row["vibration_rms_g"],
                            "bearing_pressure_bar": row["bearing_pressure_bar"],
                            "acoustic_emission_db": row["acoustic_emission_db"],
                            "oil_contamination_ppm": row["oil_contamination_ppm"],
                        },
                    )

            wo_count = conn.execute("SELECT COUNT(*) FROM workorders").fetchone()[0]
            if wo_count == 0:
                now = utc_now_iso()
                conn.execute(
                    """
                    INSERT INTO workorders (
                        wonum, siteid, assetnum, description, worktype, wopriority,
                        status, requires_human_review, review_reasons_json, created_by,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        "WO-1001", "PLANT-MIDWEST-03", "ASSET-CNC-101",
                        "Emergency Spindle Bearing Replacement Required within 48h",
                        "EM", 1, "WAPPR", 1,
                        json.dumps(["Bearing pressure slightly below 15 bar nominal baseline"]),
                        "predix-agent", now, now,
                    ),
                )

    def _row_to_asset(self, row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "asset_id": row["asset_id"],
            "asset_type": row["asset_type"],
            "site_id": row["site_id"],
            "location": row["location"],
            "operational_hours": row["operational_hours"],
            "cycles_completed": row["cycles_completed"],
            "temperature_c": row["temperature_c"],
            "vibration_rms_g": row["vibration_rms_g"],
            "bearing_pressure_bar": row["bearing_pressure_bar"],
            "acoustic_emission_db": row["acoustic_emission_db"],
            "oil_contamination_ppm": row["oil_contamination_ppm"],
            "estimated_rul_hours": row["estimated_rul_hours"],
            "failure_probability_pct": row["failure_probability_pct"],
            "maintenance_status": row["maintenance_status"],
            "anomalous_feature": row["anomalous_feature"],
            "recommended_action": row["recommended_action"],
            "telemetry_history": json.loads(row["telemetry_history_json"]),
            "updated_at": row["updated_at"],
        }

    def list_assets(self) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM assets ORDER BY asset_id").fetchall()
            return [self._row_to_asset(r) for r in rows]

    def get_asset(self, asset_id: str) -> Optional[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM assets WHERE UPPER(asset_id) = UPPER(?)", (asset_id,)
            ).fetchone()
            return self._row_to_asset(row) if row else None

    def get_recent_window(self, asset_id: str, limit: int = 30) -> List[Dict[str, Any]]:
        return self.cache.get(asset_id, limit=limit)

    def record_audit(
        self,
        *,
        actor_id: str,
        actor_role: str,
        action: str,
        target: str,
        details: Dict[str, Any],
        trace_id: Optional[str] = None,
    ) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO audit_log (actor_id, actor_role, action, target, trace_id, details_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (actor_id, actor_role, action, target, trace_id, json.dumps(details), utc_now_iso()),
            )

    def get_audit_logs(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [
                {
                    "id": r["id"],
                    "actor_id": r["actor_id"],
                    "actor_role": r["actor_role"],
                    "action": r["action"],
                    "target": r["target"],
                    "trace_id": r["trace_id"],
                    "details": json.loads(r["details_json"]),
                    "created_at": r["created_at"],
                }
                for r in rows
            ]

    def ingest_telemetry(
        self,
        *,
        asset_id: str,
        temperature_c: float,
        vibration_rms_g: float,
        bearing_pressure_bar: float,
        acoustic_emission_db: float,
        oil_contamination_ppm: float,
        prediction: Dict[str, Any],
        site_id: str = "PLANT-MIDWEST-03",
        seq: Optional[int] = None,
        source: str = "api",
    ) -> Dict[str, Any]:
        asset = self.get_asset(asset_id)
        if not asset:
            raise KeyError(f"Asset not found: {asset_id}")

        key = asset["asset_id"]
        seq_gap = 0
        if seq is not None:
            prev_seq = self._last_seq.get(key)
            if prev_seq is not None and seq > prev_seq + 1:
                seq_gap = seq - prev_seq - 1
            self._last_seq[key] = max(prev_seq or 0, seq)

        now = utc_now_iso()
        point = {
            "recorded_at": now,
            "temperature_c": temperature_c,
            "vibration_rms_g": vibration_rms_g,
            "bearing_pressure_bar": bearing_pressure_bar,
            "acoustic_emission_db": acoustic_emission_db,
            "oil_contamination_ppm": oil_contamination_ppm,
        }
        self.cache.push(key, point)

        hist = asset["telemetry_history"][-19:] + [
            {
                "hour": 0,
                "vibration": vibration_rms_g,
                "temp": temperature_c,
                "rul": prediction["estimated_rul_hours"],
            }
        ]

        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO telemetry_history (
                    asset_id, site_id, seq, source, recorded_at,
                    temperature_c, vibration_rms_g, bearing_pressure_bar,
                    acoustic_emission_db, oil_contamination_ppm,
                    estimated_rul_hours, failure_probability_pct, maintenance_status, sequence_gap
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    key, site_id, seq, source, now,
                    temperature_c, vibration_rms_g, bearing_pressure_bar,
                    acoustic_emission_db, oil_contamination_ppm,
                    prediction["estimated_rul_hours"],
                    prediction["failure_probability_pct"],
                    prediction["maintenance_status"],
                    seq_gap,
                ),
            )
            conn.execute(
                """
                UPDATE assets SET
                    temperature_c = ?, vibration_rms_g = ?, bearing_pressure_bar = ?,
                    acoustic_emission_db = ?, oil_contamination_ppm = ?,
                    estimated_rul_hours = ?, failure_probability_pct = ?,
                    maintenance_status = ?, anomalous_feature = ?, recommended_action = ?,
                    telemetry_history_json = ?, updated_at = ?
                WHERE asset_id = ?
                """,
                (
                    temperature_c, vibration_rms_g, bearing_pressure_bar,
                    acoustic_emission_db, oil_contamination_ppm,
                    prediction["estimated_rul_hours"], prediction["failure_probability_pct"],
                    prediction["maintenance_status"], prediction["primary_anomalous_feature"],
                    prediction["recommended_action"], json.dumps(hist), now, key,
                ),
            )

        return {
            "asset_id": key,
            "recorded_at": now,
            "sequence_gap": seq_gap,
            "prediction": prediction,
        }

    def push_dlq(self, topic: Optional[str], raw_payload: str, reason: str) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO telemetry_dlq (topic, raw_payload, reason, created_at) VALUES (?, ?, ?, ?)",
                (topic, raw_payload[:2000], reason, utc_now_iso()),
            )
            return int(cur.lastrowid)

    def get_dlq(self, limit: int = 30) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM telemetry_dlq ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in rows]

    def get_telemetry_aggregates(self, asset_id: str, limit: int = 24) -> List[Dict[str, Any]]:
        """Timescale-style continuous time-bucketed telemetry rollup from SQLite history."""
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    substr(recorded_at, 1, 16) AS minute_bucket,
                    COUNT(*) AS samples,
                    ROUND(AVG(temperature_c), 2) AS avg_temp_c,
                    ROUND(AVG(vibration_rms_g), 3) AS avg_vibration_g,
                    ROUND(MAX(vibration_rms_g), 3) AS max_vibration_g,
                    ROUND(AVG(bearing_pressure_bar), 2) AS avg_pressure_bar,
                    SUM(sequence_gap) AS total_seq_gaps
                FROM telemetry_history
                WHERE UPPER(asset_id) = UPPER(?)
                GROUP BY minute_bucket
                ORDER BY minute_bucket DESC
                LIMIT ?
                """,
                (asset_id, limit),
            ).fetchall()
            return [dict(r) for r in rows]

    def parse_mqtt_topic(self, topic: str) -> Optional[Dict[str, str]]:
        m = MQTT_TOPIC_RE.match(topic.strip())
        if not m:
            return None
        return m.groupdict()

    def create_workorder(
        self,
        *,
        asset_id: str,
        description: str,
        worktype: str = "CM",
        priority: int = 3,
        site_id: str = "PLANT-MIDWEST-03",
        requires_human_review: bool = False,
        review_reasons: Optional[List[str]] = None,
        created_by: str = "reliability-ui",
        cooldown_minutes: int = 30,
        failure_code: Optional[str] = None,
    ) -> Dict[str, Any]:
        reasons = list(review_reasons or [])
        with self._lock, self._connect() as conn:
            # Alert deduplication / cooldown check on open work orders for the same asset
            if cooldown_minutes > 0:
                cutoff = (datetime.now(timezone.utc) - timedelta(minutes=cooldown_minutes)).isoformat()
                dup = conn.execute(
                    """
                    SELECT * FROM workorders
                    WHERE UPPER(assetnum) = UPPER(?)
                      AND status IN ('WAPPR', 'APPR', 'INPRG')
                      AND created_at >= ?
                      AND wopriority <= ?
                    ORDER BY created_at DESC LIMIT 1
                    """,
                    (asset_id, cutoff, priority),
                ).fetchone()
                if dup:
                    return {
                        "deduplicated": True,
                        "cooldown_minutes": cooldown_minutes,
                        "workorder": self._row_to_wo(dup),
                    }

            max_row = conn.execute(
                "SELECT wonum FROM workorders WHERE wonum LIKE 'WO-%' ORDER BY LENGTH(wonum) DESC, wonum DESC LIMIT 1"
            ).fetchone()
            next_num = 1001
            if max_row:
                try:
                    next_num = int(max_row["wonum"].split("-")[1]) + 1
                except Exception:
                    next_num = 1001
            wonum = f"WO-{next_num}"
            now = utc_now_iso()
            conn.execute(
                """
                INSERT INTO workorders (
                    wonum, siteid, assetnum, description, worktype, wopriority, status,
                    requires_human_review, review_reasons_json, created_by, failure_code,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'WAPPR', ?, ?, ?, ?, ?, ?)
                """,
                (
                    wonum, site_id, asset_id.upper(), description[:200], worktype, priority,
                    1 if requires_human_review else 0, json.dumps(reasons),
                    created_by, failure_code, now, now,
                ),
            )
            row = conn.execute("SELECT * FROM workorders WHERE wonum = ?", (wonum,)).fetchone()
            return {"deduplicated": False, "workorder": self._row_to_wo(row)}

    def _row_to_wo(self, row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "wonum": row["wonum"],
            "siteid": row["siteid"],
            "assetnum": row["assetnum"],
            "description": row["description"],
            "worktype": row["worktype"],
            "wopriority": row["wopriority"],
            "status": row["status"],
            "requires_human_review": bool(row["requires_human_review"]),
            "review_reasons": json.loads(row["review_reasons_json"]),
            "created_by": row["created_by"],
            "approved_by": row["approved_by"],
            "failure_code": row["failure_code"],
            "resolution_feedback": row["resolution_feedback"],
            "human_correction_sec": row["human_correction_sec"],
            "resolution_notes": row["resolution_notes"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_workorders(self, status: Optional[str] = None, asset_id: Optional[str] = None) -> List[Dict[str, Any]]:
        query = "SELECT * FROM workorders WHERE 1=1"
        params: List[Any] = []
        if status:
            query += " AND UPPER(status) = UPPER(?)"
            params.append(status)
        if asset_id:
            query += " AND UPPER(assetnum) = UPPER(?)"
            params.append(asset_id)
        query += " ORDER BY created_at DESC, wonum DESC"
        with self._lock, self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
            return [self._row_to_wo(r) for r in rows]

    def approve_workorder(self, wonum: str, *, actor_id: str, actor_role: str) -> Dict[str, Any]:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM workorders WHERE wonum = ?", (wonum,)).fetchone()
            if not row:
                raise KeyError(f"Work order {wonum} not found")
            if row["status"] != "WAPPR":
                raise ValueError(f"Work order {wonum} is {row['status']}, cannot approve")
            # Policy gate: automated agent role cannot self-approve human-review-flagged or priority-1 tickets
            if actor_role == "agent" and (bool(row["requires_human_review"]) or row["wopriority"] == 1):
                raise PermissionError(
                    f"Policy gate blocked autonomous approval of {wonum}: human reliability engineer sign-off required."
                )
            if actor_role not in ("reliability_engineer", "admin", "agent"):
                raise PermissionError(f"Role '{actor_role}' is not authorized to approve work orders.")
            now = utc_now_iso()
            conn.execute(
                "UPDATE workorders SET status = 'APPR', approved_by = ?, updated_at = ? WHERE wonum = ?",
                (actor_id, now, wonum),
            )
            updated = conn.execute("SELECT * FROM workorders WHERE wonum = ?", (wonum,)).fetchone()
            return self._row_to_wo(updated)

    def close_workorder(
        self,
        wonum: str,
        *,
        resolution_feedback: str,
        human_correction_sec: float = 0.0,
        failure_code: Optional[str] = None,
        resolution_notes: Optional[str] = None,
    ) -> Dict[str, Any]:
        valid_fb = {"CONFIRMED_FAULT", "FALSE_ALARM", "SENSOR_CALIBRATION"}
        if resolution_feedback not in valid_fb:
            raise ValueError(f"resolution_feedback must be one of {sorted(valid_fb)}")
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM workorders WHERE wonum = ?", (wonum,)).fetchone()
            if not row:
                raise KeyError(f"Work order {wonum} not found")
            now = utc_now_iso()
            conn.execute(
                """
                UPDATE workorders SET
                    status = 'COMP',
                    resolution_feedback = ?,
                    human_correction_sec = ?,
                    failure_code = COALESCE(?, failure_code),
                    resolution_notes = ?,
                    updated_at = ?
                WHERE wonum = ?
                """,
                (resolution_feedback, human_correction_sec, failure_code, resolution_notes, now, wonum),
            )
            updated = conn.execute("SELECT * FROM workorders WHERE wonum = ?", (wonum,)).fetchone()
            return self._row_to_wo(updated)

    def get_feedback_kpis(self) -> Dict[str, Any]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM workorders").fetchall()
            closed = [r for r in rows if r["status"] == "COMP" and r["resolution_feedback"]]
            confirmed = sum(1 for r in closed if r["resolution_feedback"] == "CONFIRMED_FAULT")
            false_alarm = sum(1 for r in closed if r["resolution_feedback"] == "FALSE_ALARM")
            sensor_cal = sum(1 for r in closed if r["resolution_feedback"] == "SENSOR_CALIBRATION")
            precision = round((confirmed / len(closed)) * 100.0, 1) if closed else None
            corr_times = [float(r["human_correction_sec"]) for r in closed if r["human_correction_sec"] is not None]
            avg_corr = round(sum(corr_times) / len(corr_times), 1) if corr_times else 0.0
            return {
                "total_workorders": len(rows),
                "wappr_pending_review": sum(1 for r in rows if r["status"] == "WAPPR"),
                "approved_open": sum(1 for r in rows if r["status"] == "APPR"),
                "completed_with_feedback": len(closed),
                "confirmed_faults": confirmed,
                "false_alarms": false_alarm,
                "sensor_calibration_issues": sensor_cal,
                "field_alert_precision_pct": precision,
                "avg_human_correction_sec": avg_corr,
            }

    def register_model_version(self, model_version: str, dataset_hash: str, metrics: Dict[str, Any]) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO model_registry (model_version, dataset_hash, metrics_json, registered_at)
                VALUES (?, ?, ?, ?)
                """,
                (model_version, dataset_hash, json.dumps(metrics), utc_now_iso()),
            )

    def list_model_versions(self) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM model_registry ORDER BY registered_at DESC").fetchall()
            return [
                {
                    "model_version": r["model_version"],
                    "dataset_hash": r["dataset_hash"],
                    "metrics": json.loads(r["metrics_json"]),
                    "registered_at": r["registered_at"],
                }
                for r in rows
            ]
