import React, { useState, useEffect, useCallback } from 'react';
import {
  Wrench,
  CheckCircle2,
  ShieldAlert,
  Radio,
  Activity,
  AlertTriangle
} from 'lucide-react';
import {
  fetchWorkOrders,
  approveWorkOrder,
  closeWorkOrder,
  ingestMqttFrame,
  fetchDlq,
  fetchObservabilitySummary
} from '../services/api';

export default function WorkOrdersOps({ assets = [], actorRole, authToken, onRefreshFleet }) {
  const [workorders, setWorkorders] = useState([]);
  const [kpis, setKpis] = useState(null);
  const [dlq, setDlq] = useState([]);
  const [obsData, setObsData] = useState(null);
  const [actionMsg, setActionMsg] = useState('');
  const [closingWo, setClosingWo] = useState(null);
  const [feedbackType, setFeedbackType] = useState('CONFIRMED_FAULT');
  const [correctionSec, setCorrectionSec] = useState(45);

  const loadAll = useCallback(async () => {
    const [woRes, dlqRes, obsRes] = await Promise.all([
      fetchWorkOrders(),
      fetchDlq(),
      fetchObservabilitySummary()
    ]);
    if (woRes) {
      setWorkorders(woRes.workorders || []);
      setKpis(woRes.kpis || null);
    }
    if (dlqRes) setDlq(dlqRes);
    if (obsRes) setObsData(obsRes);
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleApprove = async (wonum) => {
    setActionMsg('');
    try {
      await approveWorkOrder(wonum, actorRole, authToken);
      setActionMsg(`Approved ${wonum} -> APPR`);
      await loadAll();
      onRefreshFleet?.();
    } catch (err) {
      setActionMsg(`Blocked (${actorRole}): ${err.message}`);
    }
  };

  const handleCloseSubmit = async (e) => {
    e.preventDefault();
    if (!closingWo) return;
    try {
      await closeWorkOrder(
        closingWo.wonum,
        {
          resolution_feedback: feedbackType,
          human_correction_sec: Number(correctionSec) || 0,
          resolution_notes: `Closed via UI by ${actorRole}`
        },
        actorRole,
        authToken
      );
      setActionMsg(`Closed ${closingWo.wonum} with feedback ${feedbackType}`);
      setClosingWo(null);
      await loadAll();
      onRefreshFleet?.();
    } catch (err) {
      setActionMsg(`Closeout failed: ${err.message}`);
    }
  };

  const handleSimulateMqtt = async (corrupt = false) => {
    const asset = assets[0]?.asset_id || 'ASSET-CNC-101';
    const topic = corrupt ? 'bad/topic/frame' : `plant/PLANT-MIDWEST-03/${asset}/telemetry`;
    const payload = corrupt
      ? '{invalid_json'
      : JSON.stringify({
          temperature_c: 91.2,
          vibration_rms_g: 4.95,
          bearing_pressure_bar: 14.0,
          acoustic_emission_db: 79.8,
          oil_contamination_ppm: 45,
          seq: Math.floor(Date.now() / 1000)
        });
    const res = await ingestMqttFrame(topic, payload, actorRole, authToken);
    setActionMsg(
      res.accepted
        ? `MQTT ingested ${res.asset_id} (status: ${res.prediction?.maintenance_status})`
        : `MQTT rejected -> DLQ #${res.dlq_id}: ${res.reason}`
    );
    await loadAll();
    onRefreshFleet?.();
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-white flex items-center gap-2">
            <Wrench className="w-5 h-5 text-cyan-400" />
            CMMS Work Orders, RBAC Safety Gate & MLOps Telemetry
          </h2>
          <p className="text-xs text-slate-400">
            SQLite-persisted Maximo-style work orders (WAPPR → APPR → COMP), technician feedback precision, MQTT DLQ, and drift PSI.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => handleSimulateMqtt(false)}
            className="px-3 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 text-cyan-300 border border-cyan-500/30 text-xs font-semibold flex items-center gap-1.5"
          >
            <Radio className="w-3.5 h-3.5" />
            <span>Ingest MQTT Frame</span>
          </button>
          <button
            type="button"
            onClick={() => handleSimulateMqtt(true)}
            className="px-3 py-1.5 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 text-rose-300 border border-rose-500/30 text-xs font-semibold"
          >
            Test Corrupt Packet (DLQ)
          </button>
        </div>
      </div>

      {actionMsg && (
        <div className="p-3 rounded-lg bg-slate-900 border border-cyan-500/40 text-xs font-mono text-cyan-200">
          {actionMsg}
        </div>
      )}

      {/* Feedback & Observability KPIs */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4 text-xs font-mono">
        <div className="p-4 rounded-xl bg-slate-900 border border-slate-800">
          <div className="text-[10px] text-slate-400 uppercase">WAPPR Pending Gate</div>
          <div className="text-2xl font-bold text-amber-400 mt-1">{kpis?.wappr_pending_review ?? 0}</div>
        </div>
        <div className="p-4 rounded-xl bg-slate-900 border border-slate-800">
          <div className="text-[10px] text-slate-400 uppercase">Field Alert Precision</div>
          <div className="text-2xl font-bold text-emerald-400 mt-1">
            {kpis?.field_alert_precision_pct != null ? `${kpis.field_alert_precision_pct}%` : 'No closeouts'}
          </div>
        </div>
        <div className="p-4 rounded-xl bg-slate-900 border border-slate-800">
          <div className="text-[10px] text-slate-400 uppercase">Avg Correction Effort</div>
          <div className="text-2xl font-bold text-cyan-400 mt-1">{kpis?.avg_human_correction_sec ?? 0}s</div>
        </div>
        <div className="p-4 rounded-xl bg-slate-900 border border-slate-800">
          <div className="text-[10px] text-slate-400 uppercase">P95 API Latency / PSI</div>
          <div className="text-2xl font-bold text-white mt-1">
            {obsData?.metrics?.latency_ms?.p95 ?? 0}ms · {obsData?.metrics?.drift_psi?.vibration_rms_g ?? 0}
          </div>
        </div>
      </div>

      {/* Work Order Table */}
      <div className="bg-slate-900 border border-slate-800 rounded-xl overflow-hidden shadow-sm">
        <div className="p-4 border-b border-slate-800 flex items-center justify-between">
          <h3 className="text-sm font-bold text-white">Persistent CMMS Work Order Queue</h3>
          <span className="text-xs font-mono text-slate-400">Active Role: {actorRole}</span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-800 bg-slate-950/60 font-mono text-[11px] text-slate-400 uppercase">
                <th className="py-3 px-4">WO #</th>
                <th className="py-3 px-4">Asset</th>
                <th className="py-3 px-4">Type / Pri</th>
                <th className="py-3 px-4">Status</th>
                <th className="py-3 px-4">Description & Gate Reasons</th>
                <th className="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {workorders.map((wo) => (
                <tr key={wo.wonum} className="hover:bg-slate-800/30">
                  <td className="py-3 px-4 font-mono font-bold text-white">{wo.wonum}</td>
                  <td className="py-3 px-4 font-mono text-cyan-300">{wo.assetnum}</td>
                  <td className="py-3 px-4 font-mono">{wo.worktype} / P{wo.wopriority}</td>
                  <td className="py-3 px-4 font-mono">
                    <span className={`px-2 py-0.5 rounded text-[11px] font-bold ${
                      wo.status === 'APPR'
                        ? 'bg-emerald-500/20 text-emerald-300'
                        : wo.status === 'COMP'
                          ? 'bg-slate-700 text-slate-300'
                          : 'bg-amber-500/20 text-amber-300'
                    }`}>
                      {wo.status}
                    </span>
                  </td>
                  <td className="py-3 px-4 space-y-1">
                    <div className="text-slate-200">{wo.description}</div>
                    {wo.requires_human_review && wo.review_reasons?.length > 0 && (
                      <div className="text-[11px] text-amber-300 flex items-center gap-1">
                        <ShieldAlert className="w-3.5 h-3.5" />
                        <span>{wo.review_reasons[0]}</span>
                      </div>
                    )}
                    {wo.resolution_feedback && (
                      <div className="text-[11px] font-mono text-emerald-300">
                        Feedback: {wo.resolution_feedback} ({wo.human_correction_sec}s)
                      </div>
                    )}
                  </td>
                  <td className="py-3 px-4 text-right space-x-2 whitespace-nowrap">
                    {wo.status === 'WAPPR' && (
                      <button
                        type="button"
                        onClick={() => handleApprove(wo.wonum)}
                        className="px-2.5 py-1 rounded bg-emerald-500/20 hover:bg-emerald-500/30 text-emerald-300 border border-emerald-500/30 font-semibold"
                      >
                        Approve (APPR)
                      </button>
                    )}
                    {wo.status !== 'COMP' && (
                      <button
                        type="button"
                        onClick={() => setClosingWo(wo)}
                        className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 font-semibold"
                      >
                        Close & Label
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Closeout Modal */}
      {closingWo && (
        <form onSubmit={handleCloseSubmit} className="bg-slate-900 border border-cyan-500/40 rounded-xl p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h4 className="text-sm font-bold text-white flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 text-emerald-400" />
              Technician Closeout Feedback for {closingWo.wonum}
            </h4>
            <button type="button" onClick={() => setClosingWo(null)} className="text-xs text-slate-400 hover:text-white">
              Cancel
            </button>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
            <label className="space-y-1">
              <span className="text-slate-400">Ground-Truth Outcome</span>
              <select value={feedbackType} onChange={(e) => setFeedbackType(e.target.value)} className="w-full bg-slate-950 border border-slate-700 rounded px-3 py-2 text-white">
                <option value="CONFIRMED_FAULT">CONFIRMED_FAULT (True Positive)</option>
                <option value="FALSE_ALARM">FALSE_ALARM (False Positive)</option>
                <option value="SENSOR_CALIBRATION">SENSOR_CALIBRATION (Sensor Fault)</option>
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-slate-400">Human Correction Time (seconds)</span>
              <input type="number" min="0" value={correctionSec} onChange={(e) => setCorrectionSec(e.target.value)} className="w-full bg-slate-950 border border-slate-700 rounded px-3 py-2 text-white" />
            </label>
          </div>
          <button type="submit" className="px-4 py-2 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold text-xs">
            Submit Closeout & Update Precision
          </button>
        </form>
      )}

      {/* MQTT DLQ + Recent Audit Log */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-5 space-y-3">
          <h3 className="text-sm font-bold text-white flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 text-rose-400" />
            MQTT Edge Dead-Letter Queue ({dlq.length})
          </h3>
          {dlq.length === 0 ? (
            <p className="text-xs text-slate-400">No malformed or rejected packets.</p>
          ) : (
            <div className="space-y-2 max-h-48 overflow-y-auto text-xs font-mono">
              {dlq.slice(0, 6).map((d) => (
                <div key={d.id} className="p-2.5 rounded bg-slate-950 border border-slate-800">
                  <div className="text-rose-300 font-bold">{d.topic || '(no topic)'}</div>
                  <div className="text-slate-400">{d.reason}</div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="bg-slate-900 border border-slate-800 rounded-xl p-5 space-y-3">
          <h3 className="text-sm font-bold text-white flex items-center gap-2">
            <Activity className="w-4 h-4 text-cyan-400" />
            Immutable Audit Trail
          </h3>
          <div className="space-y-2 max-h-48 overflow-y-auto text-xs font-mono">
            {(obsData?.audit_logs || []).slice(0, 6).map((log) => (
              <div key={log.id} className="p-2.5 rounded bg-slate-950 border border-slate-800 flex justify-between">
                <div>
                  <span className="text-cyan-300">{log.action}</span> · <span className="text-white">{log.target}</span>
                </div>
                <span className="text-slate-400">{log.actor_role}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
