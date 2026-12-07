import React, { useState, useEffect } from 'react';
import {
  LineChart,
  BarChart2,
  FileSpreadsheet,
  Waves,
  Database,
  Brain,
  ShieldCheck
} from 'lucide-react';
import SensorTelemetryChart from '../components/SensorTelemetryChart';
import {
  fetchCmapssDataset,
  fetchModelMetrics,
  fetchSurvivalAnalytics,
  runFftAnalysis
} from '../services/api';

function buildModulatedBearingWaveform(rpm = 1800, sampleRateHz = 2048, n = 512) {
  const bpfoHz = 107.36;
  const f1x = rpm / 60;
  const carrierHz = 480.0;
  const signal = [];
  for (let i = 0; i < n; i++) {
    const t = i / sampleRateHz;
    // Direct BPFO + high-frequency carrier modulated by BPFO impacts
    const mod = 1.0 + 0.85 * Math.sin(2 * Math.PI * bpfoHz * t);
    const val =
      1.3 * Math.sin(2 * Math.PI * f1x * t) +
      3.5 * Math.sin(2 * Math.PI * bpfoHz * t) +
      1.8 * mod * Math.sin(2 * Math.PI * carrierHz * t);
    signal.push(Number(val.toFixed(4)));
  }
  return signal;
}

export default function TelemetryAnalytics({ assets, selectedAsset, apiOnline = false }) {
  const [selectedUnit, setSelectedUnit] = useState(1);
  const [cmapssData, setCmapssData] = useState(null);
  const [modelMetrics, setModelMetrics] = useState(null);
  const [survivalData, setSurvivalData] = useState(null);
  const [fftResult, setFftResult] = useState(null);
  const [fftLoading, setFftLoading] = useState(false);

  const sensorCorrelations = [
    { feature: 'Vibration RMS vs Degradation', correlation: '+0.88', impact: 'Primary mechanical wear indicator' },
    { feature: 'Operating Temp vs Degradation', correlation: '+0.76', impact: 'Thermal runaway & lubrication breakdown' },
    { feature: 'Acoustic Emission vs Micro-cracks', correlation: '+0.82', impact: 'Sub-surface crystal shear & spalling' },
    { feature: 'Oil Contamination vs Bearing Life', correlation: '+0.71', impact: 'Abrasive particle wear acceleration' }
  ];

  useEffect(() => {
    let cancelled = false;
    fetchCmapssDataset(selectedUnit, 6).then((res) => {
      if (!cancelled && res) setCmapssData(res);
    });
    return () => {
      cancelled = true;
    };
  }, [selectedUnit]);

  useEffect(() => {
    let cancelled = false;
    fetchModelMetrics().then((res) => {
      if (!cancelled && res) setModelMetrics(res);
    });
    fetchSurvivalAnalytics().then((res) => {
      if (!cancelled && res) setSurvivalData(res);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const handleRunFftDemo = async () => {
    setFftLoading(true);
    const waveform = buildModulatedBearingWaveform(1800, 2048, 512);
    const res = await runFftAnalysis({
      signal: waveform,
      sample_rate_hz: 2048,
      rpm: 1800,
      amplitude_alarm_threshold: 2.5,
      envelope_band_low_hz: 250
    });
    setFftResult(res);
    setFftLoading(false);
  };

  // Build SVG points for Kaplan-Meier Survival Curve
  const kmCurve = survivalData?.kaplan_meier_curve || [];
  const kmMaxT = kmCurve.length ? kmCurve[kmCurve.length - 1].time || 362 : 362;
  const kmPoints = kmCurve
    .map((pt) => {
      const x = 35 + (pt.time / Math.max(1, kmMaxT)) * 520;
      const y = 15 + (1 - pt.survival_prob) * 140;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(' ');

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-bold text-white flex items-center gap-2">
          <LineChart className="w-5 h-5 text-cyan-400" />
          Spectral Diagnostics, Trained ML Metrics & Fleet Survival
        </h2>
        <p className="text-xs text-slate-400">
          SSE telemetry stream, Hilbert envelope FFT, engine-split NASA C-MAPSS / AI4I evaluation, and Kaplan-Meier survival.
        </p>
      </div>

      <SensorTelemetryChart
        assetId={selectedAsset?.asset_id || 'ASSET-CNC-101'}
        apiOnline={apiOnline}
      />

      {/* Trained Real Benchmark ML Evaluation Metrics */}
      {modelMetrics && (
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-5 shadow-sm space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
            <h3 className="text-sm font-bold text-white flex items-center gap-2">
              <Brain className="w-4 h-4 text-cyan-400" />
              Trained Benchmark Models (Engine-Level GroupKFold + Conformal Calibration)
            </h3>
            <span className="text-[11px] font-mono text-emerald-400">
              {modelMetrics.cmapss_fd001?.validation_protocol}
            </span>
          </div>

          <div className="grid grid-cols-2 md:grid-cols-5 gap-3 text-xs font-mono">
            <div className="p-3 rounded-lg bg-slate-950/70 border border-slate-800">
              <div className="text-[10px] text-slate-400">FD001 Test RMSE</div>
              <div className="text-lg font-bold text-cyan-400">{modelMetrics.cmapss_fd001?.test_rmse} cyc</div>
            </div>
            <div className="p-3 rounded-lg bg-slate-950/70 border border-slate-800">
              <div className="text-[10px] text-slate-400">NASA Asymmetric Score</div>
              <div className="text-lg font-bold text-amber-400">{modelMetrics.cmapss_fd001?.test_nasa_score}</div>
            </div>
            <div className="p-3 rounded-lg bg-slate-950/70 border border-slate-800">
              <div className="text-[10px] text-slate-400">Late &gt;20 Cycles</div>
              <div className="text-lg font-bold text-rose-400">
                {modelMetrics.cmapss_fd001?.test_late_gt_20_cycles} / {modelMetrics.cmapss_fd001?.test_engines}
              </div>
            </div>
            <div className="p-3 rounded-lg bg-slate-950/70 border border-slate-800">
              <div className="text-[10px] text-slate-400">Conformal Coverage</div>
              <div className="text-lg font-bold text-emerald-400">{modelMetrics.cmapss_fd001?.conformal_coverage_pct}%</div>
            </div>
            <div className="p-3 rounded-lg bg-slate-950/70 border border-slate-800">
              <div className="text-[10px] text-slate-400">AI4I 2020 CV ROC-AUC</div>
              <div className="text-lg font-bold text-white">{modelMetrics.ai4i_2020?.cv_roc_auc}</div>
            </div>
          </div>

          {/* Permutation Feature Importances */}
          {modelMetrics.feature_importances?.length > 0 && (
            <div className="space-y-2 pt-2">
              <div className="text-[11px] font-mono text-slate-400 uppercase">
                Top Permutation Feature Importances (Held-Out C-MAPSS FD001)
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                {modelMetrics.feature_importances.slice(0, 6).map((fi) => (
                  <div key={fi.feature} className="flex items-center gap-3 text-xs font-mono">
                    <span className="w-28 text-slate-300 truncate">{fi.feature}</span>
                    <div className="flex-1 bg-slate-800 h-2 rounded-full overflow-hidden">
                      <div className="bg-cyan-400 h-full" style={{ width: `${Math.min(100, fi.importance * 220)}%` }}></div>
                    </div>
                    <span className="w-14 text-right text-cyan-300">{(fi.importance * 100).toFixed(1)}%</span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Kaplan-Meier Survival Curve + Hilbert Envelope FFT */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-7 bg-slate-900 border border-slate-800 rounded-xl p-5 shadow-sm space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-bold text-white flex items-center gap-2">
              <ShieldCheck className="w-4 h-4 text-emerald-400" />
              Kaplan-Meier Fleet Survival Curve (100 C-MAPSS Engines)
            </h3>
            {survivalData && (
              <span className="text-[11px] font-mono text-slate-400">
                Median Life: {survivalData.median_lifetime_cycles} cycles
              </span>
            )}
          </div>
          {kmCurve.length > 1 ? (
            <svg viewBox="0 0 580 180" className="w-full h-44 bg-slate-950 rounded-lg border border-slate-800 p-2">
              <line x1="35" y1="15" x2="35" y2="155" stroke="#334155" strokeWidth="1" />
              <line x1="35" y1="155" x2="555" y2="155" stroke="#334155" strokeWidth="1" />
              <polyline fill="none" stroke="#10B981" strokeWidth="2.5" points={kmPoints} />
              <text x="10" y="20" fill="#94A3B8" fontSize="10" fontFamily="monospace">1.0</text>
              <text x="10" y="155" fill="#94A3B8" fontSize="10" fontFamily="monospace">0.0</text>
              <text x="460" y="172" fill="#94A3B8" fontSize="10" fontFamily="monospace">Max {kmMaxT} cyc</text>
            </svg>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {sensorCorrelations.map((c) => (
                <div key={c.feature} className="p-3 bg-slate-950/60 rounded-lg border border-slate-800/80 flex items-center justify-between">
                  <div>
                    <div className="text-xs font-semibold text-white">{c.feature}</div>
                    <div className="text-[11px] text-slate-400 mt-0.5">{c.impact}</div>
                  </div>
                  <span className="text-xs font-mono font-bold text-cyan-400">{c.correlation}</span>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="lg:col-span-5 bg-slate-900 border border-slate-800 rounded-xl p-5 shadow-sm space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-bold text-white flex items-center gap-2">
              <Waves className="w-4 h-4 text-cyan-400" />
              Hilbert Envelope & Order Tracking
            </h3>
            <button
              type="button"
              onClick={handleRunFftDemo}
              disabled={fftLoading}
              className="px-3 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 text-cyan-300 border border-cyan-500/30 text-xs font-semibold transition-colors"
            >
              {fftLoading ? 'Running FFT...' : 'Run Envelope BPFO Test'}
            </button>
          </div>
          {fftResult ? (
            <div className="p-3 rounded-lg bg-slate-950/70 border border-slate-800 text-xs space-y-1.5 font-mono">
              <div className="flex justify-between">
                <span className="text-slate-400">ISO 10816 Severity:</span>
                <span className={fftResult.severity === 'CRITICAL' ? 'text-rose-400 font-bold' : 'text-amber-400 font-bold'}>
                  {fftResult.severity} ({fftResult.overallRmsMmSec} mm/s)
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-400">Detected Order / Method:</span>
                <span className="text-cyan-300">
                  {fftResult.anomalies?.[0]?.shaftOrder ?? '--'}X ({fftResult.anomalies?.[0]?.detectionMethod ?? 'direct_fft'})
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-400">BPFO Target / Observed:</span>
                <span className="text-cyan-300">
                  {fftResult.faultFrequencies?.bpfo} Hz / {fftResult.anomalies?.[0]?.observedFrequencyHz ?? '--'} Hz
                </span>
              </div>
              <div className="text-[11px] font-sans text-slate-300 pt-1">
                {fftResult.recommendedAction}
              </div>
            </div>
          ) : (
            <div className="text-xs text-slate-400 space-y-2">
              <p>Bandpass-filters carrier energy, applies scipy Hilbert demodulation, and tracks shaft orders.</p>
              {modelMetrics?.ims_bearings?.bearings?.['Bearing 1'] && (
                <div className="p-2.5 rounded bg-slate-950/70 border border-slate-800 font-mono text-[11px]">
                  NASA IMS Bearing 1 peak RMS: {modelMetrics.ims_bearings.bearings['Bearing 1'].start_val} → {modelMetrics.ims_bearings.bearings['Bearing 1'].max_val} ({modelMetrics.ims_bearings.bearings['Bearing 1'].peak_to_baseline_ratio}x)
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* C-MAPSS Unit Explorer */}
      {cmapssData && (
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-5 shadow-sm space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <h3 className="text-sm font-bold text-white flex items-center gap-2">
                <Database className="w-4 h-4 text-cyan-400" />
                {cmapssData.dataset} ({cmapssData.subdataset})
              </h3>
              <p className="text-xs text-slate-400">
                {cmapssData.totalEngines} sample units · {cmapssData.totalCyclesRecorded} cycles
              </p>
            </div>
            <div className="flex items-center gap-1.5">
              {cmapssData.units?.map((u) => (
                <button
                  type="button"
                  key={u.unitNumber}
                  onClick={() => setSelectedUnit(u.unitNumber)}
                  className={`px-2.5 py-1 rounded text-xs font-mono border ${
                    selectedUnit === u.unitNumber
                      ? 'bg-cyan-500 text-slate-950 border-cyan-400 font-bold'
                      : 'bg-slate-950 text-slate-300 border-slate-800 hover:border-slate-700'
                  }`}
                >
                  Unit #{u.unitNumber}
                </button>
              ))}
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs font-mono">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400 text-[11px] uppercase">
                  <th className="py-2 px-3">Cycle</th>
                  <th className="py-2 px-3">RUL (Cycles)</th>
                  <th className="py-2 px-3">T30 HPC (K)</th>
                  <th className="py-2 px-3">T50 LPT (K)</th>
                  <th className="py-2 px-3">Degradation %</th>
                  <th className="py-2 px-3">Failure Mode</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {cmapssData.records?.map((rec) => (
                  <tr key={`${rec.unitNumber}-${rec.cycle}`} className="hover:bg-slate-800/30">
                    <td className="py-2 px-3 text-white font-bold">{rec.cycle}</td>
                    <td className="py-2 px-3 text-cyan-300">{rec.remainingUsefulLifeCycles}</td>
                    <td className="py-2 px-3 text-amber-300">{rec.sensors?.T30_hpcOutletTempK}</td>
                    <td className="py-2 px-3 text-rose-300">{rec.sensors?.T50_lptOutletTempK}</td>
                    <td className="py-2 px-3 text-white">{rec.degradationIndexPct}%</td>
                    <td className="py-2 px-3 text-slate-300">{rec.failureMode}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Historical Telemetry Samples Table */}
      <div className="bg-slate-900 border border-slate-800 rounded-xl overflow-hidden shadow-sm">
        <div className="p-4 border-b border-slate-800 flex items-center justify-between">
          <h3 className="text-sm font-bold text-white flex items-center gap-2">
            <FileSpreadsheet className="w-4 h-4 text-cyan-400" />
            Monitored Plant Assets & Calibrated Telemetry Snapshot
          </h3>
          <span className="text-xs text-slate-400 font-mono">{assets.length} Factory Assets Monitored</span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-800 bg-slate-950/60 font-mono text-[11px] text-slate-400 uppercase">
                <th className="py-3 px-4">Asset ID</th>
                <th className="py-3 px-4">Type</th>
                <th className="py-3 px-4">Op Hours</th>
                <th className="py-3 px-4">Temp (°C)</th>
                <th className="py-3 px-4">Vibration (g)</th>
                <th className="py-3 px-4">Pressure (bar)</th>
                <th className="py-3 px-4">RUL (hrs)</th>
                <th className="py-3 px-4 text-right">Risk %</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60 font-mono">
              {assets.map((a) => (
                <tr key={a.asset_id} className="hover:bg-slate-800/30">
                  <td className="py-3 px-4 font-bold text-white">{a.asset_id}</td>
                  <td className="py-3 px-4 text-slate-300 font-sans">{a.asset_type}</td>
                  <td className="py-3 px-4 text-slate-300">{a.operational_hours.toLocaleString()}</td>
                  <td className="py-3 px-4 text-amber-400">{a.temperature_c}</td>
                  <td className="py-3 px-4 text-cyan-400 font-bold">{a.vibration_rms_g}</td>
                  <td className="py-3 px-4 text-blue-400">{a.bearing_pressure_bar}</td>
                  <td className="py-3 px-4 font-bold text-white">{a.estimated_rul_hours}</td>
                  <td className="py-3 px-4 text-right">
                    <span className={`font-bold ${
                      a.failure_probability_pct > 70 ? 'text-rose-400' : a.failure_probability_pct > 25 ? 'text-amber-400' : 'text-emerald-400'
                    }`}>
                      {a.failure_probability_pct}%
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
