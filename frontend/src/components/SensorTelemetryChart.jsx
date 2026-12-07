import React, { useState, useEffect } from 'react';
import {
  Activity,
  AlertTriangle,
  Play,
  Pause,
  CheckCircle2,
  Flame
} from 'lucide-react';
import { getApiBase } from '../services/api';

const SENSOR_CHANNELS = {
  vibration: {
    id: 'vibration',
    name: 'Bearing Vibration RMS',
    unit: 'g',
    color: '#06B6D4', // cyan-500
    normalMin: 0.8,
    normalMax: 2.6,
    warningThreshold: 3.4,
    criticalThreshold: 4.5,
    maxScale: 6.0,
    description: 'Mechanical bearing oscillation & rotor shaft eccentricity',
  },
  temperature: {
    id: 'temperature',
    name: 'Core Turbine Temp',
    unit: '°C',
    color: '#F43F5E', // rose-500
    normalMin: 65,
    normalMax: 85,
    warningThreshold: 94,
    criticalThreshold: 105,
    maxScale: 120,
    description: 'Hot gas path thermal saturation & combustion chamber temp',
  },
  acoustic: {
    id: 'acoustic',
    name: 'Acoustic Ultrasound',
    unit: 'dB',
    color: '#F59E0B', // amber-500
    normalMin: 22,
    normalMax: 42,
    warningThreshold: 52,
    criticalThreshold: 62,
    maxScale: 80,
    description: 'Micro-crack spalling & sub-surface stress waves',
  },
};

function buildInitialSeries(channelKey) {
  const cfg = SENSOR_CHANNELS[channelKey] || SENSOR_CHANNELS.vibration;
  const init = [];
  for (let i = 30; i >= 0; i--) {
    init.push({
      time: i,
      val: Number((cfg.normalMin + Math.random() * (cfg.normalMax - cfg.normalMin)).toFixed(2))
    });
  }
  return init;
}

export default function SensorTelemetryChart({
  assetId = 'ASSET-CNC-101',
  defaultSensor = 'vibration',
  apiOnline = false,
}) {
  const [activeChannel, setActiveChannel] = useState(defaultSensor);
  const [isPlaying, setIsPlaying] = useState(true);
  const [anomalyMode, setAnomalyMode] = useState(false);
  const [sseActive, setSseActive] = useState(false);

  // Time series buffer of last 30 data points
  const [dataPoints, setDataPoints] = useState(() => buildInitialSeries(defaultSensor));

  const sensorConfig = SENSOR_CHANNELS[activeChannel];

  // Reset series when switching channels so previous channel units do not linger
  useEffect(() => {
    setDataPoints(buildInitialSeries(activeChannel));
  }, [activeChannel]);

  // Live SSE backend stream when FastAPI is connected and not injecting synthetic fault
  useEffect(() => {
    if (!isPlaying || !apiOnline || anomalyMode || typeof EventSource === 'undefined') {
      setSseActive(false);
      return;
    }

    const url = `${getApiBase()}/api/v1/telemetry/stream/${encodeURIComponent(assetId)}?interval_ms=900`;
    const es = new EventSource(url);
    es.onopen = () => setSseActive(true);
    es.onmessage = (evt) => {
      try {
        const msg = JSON.parse(evt.data);
        const raw =
          activeChannel === 'vibration'
            ? msg.vibration_rms_g
            : activeChannel === 'temperature'
              ? msg.temperature_c
              : msg.acoustic_emission_db;
        if (typeof raw === 'number' && !Number.isNaN(raw)) {
          setDataPoints((prev) => [...prev.slice(1), { time: 0, val: Number(raw.toFixed(2)) }]);
        }
      } catch {
        // Ignore malformed SSE tick
      }
    };
    es.onerror = () => {
      setSseActive(false);
      es.close();
    };
    return () => {
      setSseActive(false);
      es.close();
    };
  }, [isPlaying, apiOnline, anomalyMode, assetId, activeChannel]);

  // Fallback local stream when offline or injecting synthetic fault spikes
  useEffect(() => {
    if (!isPlaying || sseActive) return;

    const interval = setInterval(() => {
      setDataPoints((prev) => {
        const lastVal = prev[prev.length - 1]?.val || sensorConfig.normalMin;
        let nextVal;

        if (anomalyMode) {
          nextVal = Math.min(
            sensorConfig.maxScale,
            lastVal + 0.35 + Math.random() * 0.4
          );
        } else {
          const target = (sensorConfig.normalMin + sensorConfig.normalMax) / 2;
          const noise = (Math.random() - 0.5) * 0.5;
          nextVal = Math.max(
            sensorConfig.normalMin * 0.8,
            Math.min(sensorConfig.warningThreshold * 0.95, lastVal * 0.85 + target * 0.15 + noise)
          );
        }

        const rounded = parseFloat(nextVal.toFixed(2));
        return [...prev.slice(1), { time: 0, val: rounded }];
      });
    }, 600);

    return () => clearInterval(interval);
  }, [isPlaying, sseActive, anomalyMode, activeChannel, sensorConfig]);

  const currentVal = dataPoints[dataPoints.length - 1]?.val || 0;
  const isCritical = currentVal >= sensorConfig.criticalThreshold;
  const isWarning = !isCritical && currentVal >= sensorConfig.warningThreshold;

  // SVG Chart Dimensions
  const svgWidth = 640;
  const svgHeight = 240;
  const padding = { top: 20, right: 30, bottom: 30, left: 50 };
  const graphW = svgWidth - padding.left - padding.right;
  const graphH = svgHeight - padding.top - padding.bottom;

  // Scale functions
  const getY = (val) => {
    const ratio = Math.max(0, Math.min(1, val / sensorConfig.maxScale));
    return padding.top + graphH * (1 - ratio);
  };

  const getX = (index) => {
    return padding.left + (index / (dataPoints.length - 1)) * graphW;
  };

  // Build SVG path
  const points = dataPoints.map((pt, idx) => `${getX(idx)},${getY(pt.val)}`).join(' ');
  const areaPath = `${points} L ${padding.left + graphW},${padding.top + graphH} L ${padding.left},${padding.top + graphH} Z`;

  const warningY = getY(sensorConfig.warningThreshold);
  const criticalY = getY(sensorConfig.criticalThreshold);

  return (
    <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-2xl space-y-6">
      {/* Header and Telemetry Mode */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 pb-4 border-b border-slate-800">
        <div>
          <div className="flex items-center gap-2 text-cyan-400 text-xs font-semibold uppercase tracking-wider mb-1">
            <Activity className="h-4 w-4" />
            Live Vibration & Sensor Telemetry
          </div>
          <h2 className="text-xl font-extrabold text-white tracking-tight flex items-center gap-2">
            Multi-Sensor Time Series & Anomaly Bands
            <span className="text-xs px-2.5 py-0.5 rounded-full bg-slate-800 text-slate-300 font-mono border border-slate-700">
              {assetId}
            </span>
          </h2>
          <p className="text-xs text-slate-400 mt-1">
            Real-time multi-spectral signal processing with dynamic ISO-10816 threshold alert envelopes.
          </p>
        </div>

        {/* Controls */}
        <div className="flex items-center gap-2">
          <button
            onClick={() => setAnomalyMode(!anomalyMode)}
            className={`px-3 py-1.5 rounded-lg text-xs font-bold transition-all flex items-center gap-1.5 ${
              anomalyMode
                ? 'bg-rose-500 text-white shadow-lg shadow-rose-500/30 animate-pulse'
                : 'bg-slate-800 hover:bg-slate-700 text-slate-300'
            }`}
          >
            <Flame className="h-3.5 w-3.5" />
            <span>{anomalyMode ? 'Simulating Fault Spike' : 'Inject Anomaly'}</span>
          </button>

          <button
            onClick={() => setIsPlaying(!isPlaying)}
            className="p-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 transition-colors"
            title={isPlaying ? 'Pause Stream' : 'Resume Stream'}
          >
            {isPlaying ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4 text-emerald-400" />}
          </button>
        </div>
      </div>

      {/* Channel Switcher Pills */}
      <div className="flex items-center gap-2">
        {Object.values(SENSOR_CHANNELS).map((chan) => (
          <button
            key={chan.id}
            onClick={() => {
              setActiveChannel(chan.id);
              setAnomalyMode(false);
            }}
            className={`px-3.5 py-2 rounded-xl text-xs font-bold transition-all flex items-center gap-2 ${
              activeChannel === chan.id
                ? 'bg-cyan-500 text-slate-950 shadow-md shadow-cyan-500/20'
                : 'bg-slate-950 text-slate-400 hover:text-white border border-slate-800'
            }`}
          >
            <span
              className="h-2 w-2 rounded-full"
              style={{ backgroundColor: chan.color }}
            />
            <span>{chan.name}</span>
          </button>
        ))}
      </div>

      {/* SVG Time Series Chart with Anomaly Bands */}
      <div className="bg-slate-950 border border-slate-800 rounded-2xl p-4 relative overflow-hidden">
        {/* Warning Badge Overlay */}
        <div className="absolute top-4 right-4 flex items-center gap-2">
          {isCritical ? (
            <span className="flex items-center gap-1.5 px-3 py-1 rounded-full bg-rose-500/20 text-rose-400 border border-rose-500/30 text-xs font-bold animate-pulse">
              <AlertTriangle className="h-4 w-4" />
              CRITICAL ANOMALY BREACH ({currentVal} {sensorConfig.unit})
            </span>
          ) : isWarning ? (
            <span className="flex items-center gap-1.5 px-3 py-1 rounded-full bg-amber-500/20 text-amber-400 border border-amber-500/30 text-xs font-bold">
              <AlertTriangle className="h-4 w-4" />
              ELEVATED WARNING ({currentVal} {sensorConfig.unit})
            </span>
          ) : (
            <span className="flex items-center gap-1.5 px-3 py-1 rounded-full bg-emerald-500/20 text-emerald-400 border border-emerald-500/30 text-xs font-bold">
              <CheckCircle2 className="h-4 w-4" />
              NOMINAL OPERATING BAND
            </span>
          )}
        </div>

        <svg className="w-full h-64 overflow-visible" viewBox={`0 0 ${svgWidth} ${svgHeight}`}>
          <defs>
            <linearGradient id="streamGrad" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={sensorConfig.color} stopOpacity="0.4" />
              <stop offset="100%" stopColor={sensorConfig.color} stopOpacity="0.0" />
            </linearGradient>
          </defs>

          {/* Shaded Critical Danger Zone Above Critical Threshold */}
          <rect
            x={padding.left}
            y={padding.top}
            width={graphW}
            height={criticalY - padding.top}
            fill="#EF4444"
            fillOpacity="0.12"
          />

          {/* Warning Zone Band */}
          <rect
            x={padding.left}
            y={criticalY}
            width={graphW}
            height={warningY - criticalY}
            fill="#F59E0B"
            fillOpacity="0.08"
          />

          {/* Critical Threshold Line */}
          <line
            x1={padding.left}
            y1={criticalY}
            x2={padding.left + graphW}
            y2={criticalY}
            stroke="#EF4444"
            strokeWidth="1.5"
            strokeDasharray="4,4"
          />
          <text
            x={padding.left + graphW - 5}
            y={criticalY - 5}
            fill="#EF4444"
            fontSize="10"
            fontFamily="monospace"
            textAnchor="end"
            fontWeight="bold"
          >
            CRITICAL ({sensorConfig.criticalThreshold} {sensorConfig.unit})
          </text>

          {/* Warning Threshold Line */}
          <line
            x1={padding.left}
            y1={warningY}
            x2={padding.left + graphW}
            y2={warningY}
            stroke="#F59E0B"
            strokeWidth="1.5"
            strokeDasharray="4,4"
          />
          <text
            x={padding.left + graphW - 5}
            y={warningY - 5}
            fill="#F59E0B"
            fontSize="10"
            fontFamily="monospace"
            textAnchor="end"
            fontWeight="bold"
          >
            WARNING ({sensorConfig.warningThreshold} {sensorConfig.unit})
          </text>

          {/* Chart Grid Lines */}
          {[0.25, 0.5, 0.75].map((pct) => {
            const gy = padding.top + graphH * pct;
            return (
              <line
                key={pct}
                x1={padding.left}
                y1={gy}
                x2={padding.left + graphW}
                y2={gy}
                stroke="#1E293B"
                strokeWidth="1"
              />
            );
          })}

          {/* Area Fill */}
          <path d={areaPath} fill="url(#streamGrad)" />

          {/* Time Series Stroke */}
          <polyline
            fill="none"
            stroke={sensorConfig.color}
            strokeWidth="2.5"
            strokeLinecap="round"
            strokeLinejoin="round"
            points={points}
          />

          {/* Latest Point Pulsing Dot */}
          {dataPoints.length > 0 && (
            <circle
              cx={getX(dataPoints.length - 1)}
              cy={getY(currentVal)}
              r="5"
              fill={isCritical ? '#EF4444' : sensorConfig.color}
              stroke="#FFFFFF"
              strokeWidth="2"
            />
          )}

          {/* Y Axis Labels */}
          <text
            x={padding.left - 10}
            y={padding.top + 5}
            fill="#64748B"
            fontSize="10"
            fontFamily="monospace"
            textAnchor="end"
          >
            {sensorConfig.maxScale} {sensorConfig.unit}
          </text>
          <text
            x={padding.left - 10}
            y={padding.top + graphH}
            fill="#64748B"
            fontSize="10"
            fontFamily="monospace"
            textAnchor="end"
          >
            0
          </text>
        </svg>

        <div className="flex items-center justify-between text-[11px] text-slate-500 pt-2 border-t border-slate-800/80">
          <span>T - 30 samples</span>
          <span className="font-mono">
            {sseActive ? 'Backend SSE Stream (/api/v1/telemetry/stream)' : 'Local Simulation Stream'}
          </span>
          <span className="font-bold text-white">Current (T = 0s)</span>
        </div>
      </div>

      {/* Telemetry Metrics Bar */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div className="p-4 rounded-xl bg-slate-950/80 border border-slate-800">
          <div className="text-[10px] uppercase font-bold text-slate-500">Instantaneous Signal</div>
          <div className="font-mono font-black text-2xl text-white mt-1">
            {currentVal} <span className="text-sm font-normal text-slate-400">{sensorConfig.unit}</span>
          </div>
          <div className="text-[11px] text-slate-400 mt-1">{sensorConfig.description}</div>
        </div>

        <div className="p-4 rounded-xl bg-slate-950/80 border border-slate-800">
          <div className="text-[10px] uppercase font-bold text-slate-500">ISO-10816 Envelope</div>
          <div className="font-mono font-bold text-base text-cyan-400 mt-1">
            {sensorConfig.normalMin} - {sensorConfig.normalMax} {sensorConfig.unit}
          </div>
          <div className="text-[11px] text-slate-400 mt-1">
            Permissible continuous vibration baseline
          </div>
        </div>

        <div className="p-4 rounded-xl bg-slate-950/80 border border-slate-800">
          <div className="text-[10px] uppercase font-bold text-slate-500">Bearing RUL Forecast</div>
          <div className={`font-mono font-bold text-base mt-1 ${
            isCritical ? 'text-rose-400' : isWarning ? 'text-amber-400' : 'text-emerald-400'
          }`}>
            {isCritical
              ? `${Math.max(24, Math.round((1 - currentVal / sensorConfig.maxScale) * 400))} Cycles (Urgent)`
              : isWarning
                ? `${Math.max(180, Math.round((1 - currentVal / sensorConfig.maxScale) * 1100))} Cycles (Watch)`
                : `${Math.round(1200 + Math.max(0, 1 - currentVal / sensorConfig.criticalThreshold) * 600).toLocaleString()} Cycles (Healthy)`}
          </div>
          <div className="text-[11px] text-slate-400 mt-1">Remaining Useful Life estimation</div>
        </div>
      </div>
    </div>
  );
}
