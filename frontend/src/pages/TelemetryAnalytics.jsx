import React, { useState, useEffect } from 'react';
import {
  LineChart,
  BarChart2,
  FileSpreadsheet,
  Waves,
  Database
} from 'lucide-react';
import SensorTelemetryChart from '../components/SensorTelemetryChart';
import { fetchCmapssDataset, runFftAnalysis } from '../services/api';

function buildBearingFaultWaveform(rpm = 1800, sampleRateHz = 2048, n = 512) {
  // Synthetic 6205 outer-race defect (BPFO ~107.36 Hz at 1800 RPM) + 1X shaft unbalance (30 Hz)
  const bpfoHz = 107.36;
  const f1x = rpm / 60;
  const signal = [];
  for (let i = 0; i < n; i++) {
    const t = i / sampleRateHz;
    const val =
      1.6 * Math.sin(2 * Math.PI * f1x * t) +
      3.9 * Math.sin(2 * Math.PI * bpfoHz * t) +
      0.25 * Math.sin(2 * Math.PI * 240 * t);
    signal.push(Number(val.toFixed(4)));
  }
  return signal;
}

export default function TelemetryAnalytics({ assets, selectedAsset }) {
  const [selectedUnit, setSelectedUnit] = useState(1);
  const [cmapssData, setCmapssData] = useState(null);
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
    fetchCmapssDataset(selectedUnit, 8).then((res) => {
      if (!cancelled && res) setCmapssData(res);
    });
    return () => {
      cancelled = true;
    };
  }, [selectedUnit]);

  const handleRunFftDemo = async () => {
    setFftLoading(true);
    const waveform = buildBearingFaultWaveform(1800, 2048, 512);
    const res = await runFftAnalysis({
      signal: waveform,
      sample_rate_hz: 2048,
      rpm: 1800,
      amplitude_alarm_threshold: 2.5
    });
    setFftResult(res);
    setFftLoading(false);
  };

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-bold text-white flex items-center gap-2">
          <LineChart className="w-5 h-5 text-cyan-400" />
          Sensor Degradation & Spectral Analytics
        </h2>
        <p className="text-xs text-slate-400">
          Streaming sensor bounds, Cooley-Tukey FFT bearing fault diagnosis, and NASA C-MAPSS FD001 telemetry.
        </p>
      </div>

      {/* Live Streaming Sensor Chart (previously unmounted component now integrated) */}
      <SensorTelemetryChart assetId={selectedAsset?.asset_id || 'ASSET-CNC-101'} />

      {/* Feature Correlation Grid & FFT Diagnostic Runner */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-7 bg-slate-900 border border-slate-800 rounded-xl p-5 shadow-sm">
          <h3 className="text-sm font-bold text-white mb-3 flex items-center gap-2">
            <BarChart2 className="w-4 h-4 text-cyan-400" />
            ML Feature Importance & Degradation Pearson Correlation
          </h3>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {sensorCorrelations.map((c) => (
              <div key={c.feature} className="p-3.5 bg-slate-950/60 rounded-lg border border-slate-800/80 flex items-center justify-between">
                <div>
                  <div className="text-xs font-semibold text-white">{c.feature}</div>
                  <div className="text-[11px] text-slate-400 mt-0.5">{c.impact}</div>
                </div>
                <span className="text-xs font-mono font-bold text-cyan-400 bg-cyan-500/10 px-2 py-1 rounded border border-cyan-500/20">
                  {c.correlation}
                </span>
              </div>
            ))}
          </div>
        </div>

        <div className="lg:col-span-5 bg-slate-900 border border-slate-800 rounded-xl p-5 shadow-sm space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-bold text-white flex items-center gap-2">
              <Waves className="w-4 h-4 text-cyan-400" />
              Bearing FFT Spectral Check (6205)
            </h3>
            <button
              type="button"
              onClick={handleRunFftDemo}
              disabled={fftLoading}
              className="px-3 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 text-cyan-300 border border-cyan-500/30 text-xs font-semibold transition-colors"
            >
              {fftLoading ? 'Running FFT...' : 'Run BPFO Fault Test'}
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
            <p className="text-xs text-slate-400">
              Executes backend Hanning-windowed FFT against a 1,800 RPM synthetic bearing waveform (`POST /api/v1/signals/fft`).
            </p>
          )}
        </div>
      </div>

      {/* C-MAPSS Unit Degradation Explorer */}
      {cmapssData && (
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-5 shadow-sm space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <h3 className="text-sm font-bold text-white flex items-center gap-2">
                <Database className="w-4 h-4 text-cyan-400" />
                {cmapssData.dataset} ({cmapssData.subdataset})
              </h3>
              <p className="text-xs text-slate-400">
                {cmapssData.totalEngines} turbofan units · {cmapssData.totalCyclesRecorded} recorded duty cycles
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
