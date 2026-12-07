// Predictive Maintenance API Service

export const getApiBase = () => {
  if (typeof import.meta !== 'undefined' && import.meta.env && import.meta.env.VITE_API_BASE_URL) {
    return import.meta.env.VITE_API_BASE_URL;
  }
  return '';
};

const ASSET_BASELINES = {
  default: { temp_c: 60.0, temp_scale: 40.0, vib_g: 1.0, vib_scale: 3.0, pres_bar: 15.0, min_safe_pres_bar: 10.0, pres_scale: 15.0, acoustic_db: 45.0, acoustic_scale: 35.0, oil_ppm: 10.0, oil_scale: 50.0 },
  cnc_spindle: { temp_c: 60.0, temp_scale: 35.0, vib_g: 1.0, vib_scale: 3.5, pres_bar: 15.0, min_safe_pres_bar: 11.0, pres_scale: 12.0, acoustic_db: 45.0, acoustic_scale: 35.0, oil_ppm: 10.0, oil_scale: 40.0 },
  gas_turbine: { temp_c: 126.0, temp_scale: 32.0, vib_g: 1.5, vib_scale: 3.0, pres_bar: 26.0, min_safe_pres_bar: 18.0, pres_scale: 15.0, acoustic_db: 55.0, acoustic_scale: 35.0, oil_ppm: 14.0, oil_scale: 45.0 },
  hydraulic_pump: { temp_c: 60.0, temp_scale: 40.0, vib_g: 1.0, vib_scale: 3.0, pres_bar: 16.5, min_safe_pres_bar: 11.0, pres_scale: 15.0, acoustic_db: 45.0, acoustic_scale: 35.0, oil_ppm: 10.0, oil_scale: 50.0 },
  gas_compressor: { temp_c: 75.0, temp_scale: 42.0, vib_g: 1.2, vib_scale: 3.0, pres_bar: 18.0, min_safe_pres_bar: 12.0, pres_scale: 15.0, acoustic_db: 48.0, acoustic_scale: 35.0, oil_ppm: 12.0, oil_scale: 45.0 },
  induction_motor: { temp_c: 58.0, temp_scale: 40.0, vib_g: 1.0, vib_scale: 3.0, pres_bar: 13.5, min_safe_pres_bar: 9.0, pres_scale: 15.0, acoustic_db: 42.0, acoustic_scale: 35.0, oil_ppm: 8.0, oil_scale: 50.0 }
};

export function resolveAssetClass(assetType = '', assetId = '') {
  const hint = `${assetType || ''} ${assetId || ''}`.toLowerCase();
  if (hint.includes('turbine') || hint.includes('turbofan')) return 'gas_turbine';
  if (hint.includes('cnc') || hint.includes('spindle')) return 'cnc_spindle';
  if (hint.includes('pump') || hint.includes('hydraulic')) return 'hydraulic_pump';
  if (hint.includes('comp') || hint.includes('compressor')) return 'gas_compressor';
  if (hint.includes('motor') || hint.includes('drive')) return 'induction_motor';
  if (assetType && ASSET_BASELINES[assetType.trim().toLowerCase()]) {
    return assetType.trim().toLowerCase();
  }
  return 'default';
}

export const fallbackAssets = [
  {
    asset_id: "ASSET-CNC-101",
    asset_type: "5-Axis CNC Milling Spindle",
    location: "Factory Floor 2 - Precision Machining Bay",
    operational_hours: 4820,
    cycles_completed: 1240,
    temperature_c: 89.4,
    vibration_rms_g: 4.82,
    bearing_pressure_bar: 14.2,
    acoustic_emission_db: 78.5,
    oil_contamination_ppm: 42,
    estimated_rul_hours: 48,
    failure_probability_pct: 87.4,
    maintenance_status: "CRITICAL_ALERT",
    anomalous_feature: "vibration_rms_g",
    recommended_action: "Emergency Spindle Bearing Replacement Required within 48h",
    telemetry_history: [
      { hour: -24, vibration: 3.1, temp: 78.0, rul: 120 },
      { hour: -18, vibration: 3.6, temp: 81.5, rul: 95 },
      { hour: -12, vibration: 4.1, temp: 84.8, rul: 74 },
      { hour: -6, vibration: 4.5, temp: 87.2, rul: 60 },
      { hour: 0, vibration: 4.82, temp: 89.4, rul: 48 }
    ]
  },
  {
    asset_id: "ASSET-TURBINE-04",
    asset_type: "Industrial Gas Turbofan Unit 4",
    location: "Power Generation Station East",
    operational_hours: 12450,
    cycles_completed: 3810,
    temperature_c: 142.1,
    vibration_rms_g: 2.15,
    bearing_pressure_bar: 28.6,
    acoustic_emission_db: 62.0,
    oil_contamination_ppm: 18,
    estimated_rul_hours: 310,
    failure_probability_pct: 24.1,
    maintenance_status: "DEGRADED_WARNING",
    anomalous_feature: "temperature_c",
    recommended_action: "Schedule Thermal Heat Shield Inspection in Next Cycle",
    telemetry_history: [
      { hour: -24, vibration: 1.9, temp: 136.0, rul: 380 },
      { hour: -18, vibration: 2.0, temp: 138.2, rul: 360 },
      { hour: -12, vibration: 2.05, temp: 139.8, rul: 340 },
      { hour: -6, vibration: 2.10, temp: 141.0, rul: 325 },
      { hour: 0, vibration: 2.15, temp: 142.1, rul: 310 }
    ]
  },
  {
    asset_id: "ASSET-PUMP-209",
    asset_type: "High-Pressure Hydraulic Feed Pump",
    location: "Chemical Synthesis Reactor 3",
    operational_hours: 8120,
    cycles_completed: 2900,
    temperature_c: 64.2,
    vibration_rms_g: 1.20,
    bearing_pressure_bar: 18.0,
    acoustic_emission_db: 45.2,
    oil_contamination_ppm: 8,
    estimated_rul_hours: 1240,
    failure_probability_pct: 4.2,
    maintenance_status: "HEALTHY_NOMINAL",
    anomalous_feature: "none",
    recommended_action: "Routine Lubrication Top-up at 1500h",
    telemetry_history: [
      { hour: -24, vibration: 1.18, temp: 63.8, rul: 1264 },
      { hour: -18, vibration: 1.19, temp: 64.0, rul: 1258 },
      { hour: -12, vibration: 1.20, temp: 64.1, rul: 1252 },
      { hour: -6, vibration: 1.20, temp: 64.1, rul: 1246 },
      { hour: 0, vibration: 1.20, temp: 64.2, rul: 1240 }
    ]
  },
  {
    asset_id: "ASSET-COMP-88",
    asset_type: "Centrifugal Gas Compressor",
    location: "Cryogenic Separation Line 1",
    operational_hours: 9640,
    cycles_completed: 3120,
    temperature_c: 108.5,
    vibration_rms_g: 3.95,
    bearing_pressure_bar: 22.4,
    acoustic_emission_db: 81.4,
    oil_contamination_ppm: 56,
    estimated_rul_hours: 84,
    failure_probability_pct: 79.2,
    maintenance_status: "CRITICAL_ALERT",
    anomalous_feature: "acoustic_emission_db",
    recommended_action: "Replace Compressor Seal & Check Impeller Imbalance",
    telemetry_history: [
      { hour: -24, vibration: 3.2, temp: 99.0, rul: 160 },
      { hour: -18, vibration: 3.4, temp: 102.5, rul: 138 },
      { hour: -12, vibration: 3.6, temp: 104.8, rul: 115 },
      { hour: -6, vibration: 3.8, temp: 106.5, rul: 98 },
      { hour: 0, vibration: 3.95, temp: 108.5, rul: 84 }
    ]
  },
  {
    asset_id: "ASSET-MOTOR-55",
    asset_type: "Heavy Induction Drive Motor 250kW",
    location: "Automated Rolling Mill B",
    operational_hours: 3400,
    cycles_completed: 950,
    temperature_c: 58.0,
    vibration_rms_g: 0.92,
    bearing_pressure_bar: 12.5,
    acoustic_emission_db: 41.0,
    oil_contamination_ppm: 6,
    estimated_rul_hours: 2400,
    failure_probability_pct: 2.1,
    maintenance_status: "HEALTHY_NOMINAL",
    anomalous_feature: "none",
    recommended_action: "Normal Operating Parameter; Continue Telemetry Monitoring",
    telemetry_history: [
      { hour: -24, vibration: 0.91, temp: 57.5, rul: 2424 },
      { hour: -18, vibration: 0.91, temp: 57.8, rul: 2418 },
      { hour: -12, vibration: 0.92, temp: 57.9, rul: 2412 },
      { hour: -6, vibration: 0.92, temp: 58.0, rul: 2406 },
      { hour: 0, vibration: 0.92, temp: 58.0, rul: 2400 }
    ]
  }
];

export function computeLocalRulPrediction(sensorData) {
  const assetClass = resolveAssetClass(sensorData.asset_type, sensorData.asset_id);
  const base = ASSET_BASELINES[assetClass];

  const vibScore = Math.max(0.0, (sensorData.vibration_rms_g - base.vib_g) / base.vib_scale);
  const tempScore = Math.max(0.0, (sensorData.temperature_c - base.temp_c) / base.temp_scale);
  const acousticScore = Math.max(0.0, (sensorData.acoustic_emission_db - base.acoustic_db) / base.acoustic_scale);
  const oilScore = Math.max(0.0, (sensorData.oil_contamination_ppm - base.oil_ppm) / base.oil_scale);

  const overPres = Math.max(0.0, (sensorData.bearing_pressure_bar - base.pres_bar) / base.pres_scale);
  const underPres = base.min_safe_pres_bar > 0
    ? Math.max(0.0, (base.min_safe_pres_bar - sensorData.bearing_pressure_bar) / base.min_safe_pres_bar)
    : 0.0;
  const presScore = Math.max(overPres, underPres * 1.5);

  let degIdx = 0.35 * vibScore + 0.25 * tempScore + 0.15 * acousticScore + 0.15 * oilScore + 0.10 * presScore;
  if (underPres >= 0.45) {
    degIdx = Math.max(degIdx, 0.55 + 0.35 * underPres);
  }

  const failProb = Math.min(99.0, Math.max(1.0, Math.round(degIdx * 1000) / 10));
  const rulHours = Math.max(12, Math.round(2600.0 * Math.exp(-0.045 * failProb)));
  const p10Rul = Math.max(8, Math.round(rulHours * 0.82));
  const p90Rul = Math.round(rulHours * 1.18);

  const sensorFaultReasons = [];
  if (
    sensorData.vibration_rms_g >= 3.5 &&
    Math.abs(sensorData.temperature_c - base.temp_c) <= 4.0 &&
    Math.abs(sensorData.acoustic_emission_db - base.acoustic_db) <= 4.0 &&
    Math.abs(sensorData.oil_contamination_ppm - base.oil_ppm) <= 4.0
  ) {
    sensorFaultReasons.push('Isolated high vibration spike without corroborating acoustic emission, thermal rise, or oil debris');
  }
  const sensorFaultSuspected = sensorFaultReasons.length > 0;

  let status = 'HEALTHY_NOMINAL';
  let action = 'Nominal operating parameters. Maintain continuous sensor telemetry.';
  if (sensorFaultSuspected) {
    status = 'SENSOR_FAULT_SUSPECTED';
    action = 'Hold mechanical shutdown: verify sensor wiring/calibration before dispatching teardown crew.';
  } else if (failProb > 70.0) {
    status = 'CRITICAL_ALERT';
    action = 'Immediate technician dispatch required: imminent component failure.';
  } else if (failProb > 25.0) {
    status = 'DEGRADED_WARNING';
    action = 'Plan maintenance inspection within next scheduled work shift.';
  }

  const features = [
    ['vibration_rms_g', Number(vibScore.toFixed(4))],
    ['temperature_c', Number(tempScore.toFixed(4))],
    ['acoustic_emission_db', Number(acousticScore.toFixed(4))],
    ['oil_contamination_ppm', Number(oilScore.toFixed(4))],
    ['bearing_pressure_bar', Number(presScore.toFixed(4))]
  ].sort((a, b) => b[1] - a[1]);

  const anomalousFeature = features[0][1] >= 0.12 ? features[0][0] : 'none';
  const contributingFactors = features
    .filter(([, score]) => score >= 0.12)
    .map(([feature, normalized_deviation]) => ({ feature, normalized_deviation }));

  const reviewReasons = [...sensorFaultReasons];
  if (underPres > 0.2) reviewReasons.push('Bearing lubrication pressure below safe minimum envelope');
  if (Math.abs(failProb - 25.0) <= 3.0 || Math.abs(failProb - 70.0) <= 3.0) {
    reviewReasons.push('Failure probability sits within +-3% of decision threshold boundary');
  }

  return {
    estimated_rul_hours: rulHours,
    p10_rul_hours: p10Rul,
    p90_rul_hours: p90Rul,
    failure_probability_pct: failProb,
    maintenance_status: status,
    primary_anomalous_feature: anomalousFeature,
    contributing_factors: contributingFactors,
    recommended_action: action,
    degradation_index: Math.round(degIdx * 1000) / 1000,
    asset_class_applied: assetClass,
    pressure_starvation_detected: underPres > 0.2,
    sensor_fault_suspected: sensorFaultSuspected,
    sensor_fault_reasons: sensorFaultReasons,
    requires_human_review: reviewReasons.length > 0,
    review_reasons: reviewReasons,
    _source: 'fallback'
  };
}

function authHeaders(role = 'operator', token = null) {
  const headers = { 'Content-Type': 'application/json', 'X-Actor-Role': role };
  if (token) headers.Authorization = `Bearer ${token}`;
  return headers;
}

export async function checkApiHealth() {
  try {
    const res = await fetch(`${getApiBase()}/health`);
    if (!res.ok) return { online: false };
    const data = await res.json();
    return { online: data?.status === 'healthy', ...data };
  } catch {
    return { online: false };
  }
}

export async function issueAuthToken(actorId, role) {
  try {
    const res = await fetch(`${getApiBase()}/api/v1/auth/token`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ actor_id: actorId, role })
    });
    if (!res.ok) return null;
    return await res.json();
  } catch {
    return null;
  }
}

export async function fetchAssets() {
  try {
    const res = await fetch(`${getApiBase()}/api/v1/assets`);
    if (!res.ok) throw new Error('Network error');
    return await res.json();
  } catch {
    return fallbackAssets;
  }
}

export async function fetchSummary() {
  try {
    const res = await fetch(`${getApiBase()}/api/v1/telemetry/summary`);
    if (!res.ok) throw new Error('Network error');
    return await res.json();
  } catch {
    return {
      total_monitored_assets: 5,
      critical_alerts_count: 2,
      warning_degraded_count: 1,
      healthy_nominal_count: 2,
      fleet_average_rul_hours: 816.4
    };
  }
}

export async function runPredictRul(sensorData) {
  try {
    const res = await fetch(`${getApiBase()}/api/v1/predict`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(sensorData)
    });
    if (!res.ok) throw new Error('Prediction API error');
    const data = await res.json();
    return { ...data, _source: 'api' };
  } catch {
    return computeLocalRulPrediction(sensorData);
  }
}

export async function optimizeMaintenance(payload) {
  try {
    const res = await fetch(`${getApiBase()}/api/v1/optimize/maintenance`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    if (!res.ok) throw new Error('Optimize error');
    return await res.json();
  } catch {
    return null;
  }
}

export async function fetchCmapssDataset(unitNumber = 1, limit = 15) {
  try {
    const params = new URLSearchParams({ limit: String(limit) });
    if (unitNumber) params.set('unit_number', String(unitNumber));
    const res = await fetch(`${getApiBase()}/api/v1/datasets/cmapss?${params.toString()}`);
    if (!res.ok) throw new Error('Dataset API error');
    return await res.json();
  } catch {
    return null;
  }
}

export async function fetchModelMetrics() {
  try {
    const res = await fetch(`${getApiBase()}/api/v1/model/metrics`);
    if (!res.ok) return null;
    return await res.json();
  } catch {
    return null;
  }
}

export async function fetchSurvivalAnalytics() {
  try {
    const res = await fetch(`${getApiBase()}/api/v1/analytics/survival`);
    if (!res.ok) return null;
    return await res.json();
  } catch {
    return null;
  }
}

export async function runFftAnalysis(payload) {
  try {
    const res = await fetch(`${getApiBase()}/api/v1/signals/fft`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    if (!res.ok) throw new Error('FFT API error');
    return await res.json();
  } catch {
    return null;
  }
}

export async function fetchWorkOrders() {
  try {
    const res = await fetch(`${getApiBase()}/api/v1/workorders`);
    if (!res.ok) return null;
    return await res.json();
  } catch {
    return null;
  }
}

export async function createWorkOrder(payload, role = 'operator', token = null) {
  const res = await fetch(`${getApiBase()}/api/v1/workorders`, {
    method: 'POST',
    headers: authHeaders(role, token),
    body: JSON.stringify(payload)
  });
  const body = await res.json();
  if (!res.ok) throw new Error(body?.detail || 'Failed to create work order');
  return body;
}

export async function approveWorkOrder(wonum, role = 'reliability_engineer', token = null) {
  const res = await fetch(`${getApiBase()}/api/v1/workorders/${encodeURIComponent(wonum)}/approve`, {
    method: 'POST',
    headers: authHeaders(role, token)
  });
  const body = await res.json();
  if (!res.ok) throw new Error(body?.detail || 'Approval blocked');
  return body;
}

export async function closeWorkOrder(wonum, payload, role = 'reliability_engineer', token = null) {
  const res = await fetch(`${getApiBase()}/api/v1/workorders/${encodeURIComponent(wonum)}/close`, {
    method: 'POST',
    headers: authHeaders(role, token),
    body: JSON.stringify(payload)
  });
  const body = await res.json();
  if (!res.ok) throw new Error(body?.detail || 'Closeout failed');
  return body;
}

export async function ingestMqttFrame(topic, payload, role = 'operator', token = null) {
  const res = await fetch(`${getApiBase()}/api/v1/telemetry/mqtt`, {
    method: 'POST',
    headers: authHeaders(role, token),
    body: JSON.stringify({ topic, payload })
  });
  return await res.json();
}

export async function fetchDlq() {
  try {
    const res = await fetch(`${getApiBase()}/api/v1/telemetry/dlq`);
    if (!res.ok) return [];
    return await res.json();
  } catch {
    return [];
  }
}

export async function fetchObservabilitySummary() {
  try {
    const res = await fetch(`${getApiBase()}/api/v1/observability/summary`);
    if (!res.ok) return null;
    return await res.json();
  } catch {
    return null;
  }
}
