import test from 'node:test';
import assert from 'node:assert/strict';

import { RulEstimator, ASSET_HEALTH_STATUS } from '../src/ml/rulEstimator.js';
import {
  VibrationSpectralAnalyzer,
  VIBRATION_SEVERITY,
  BEARING_DEFECT_TYPES,
  cooleyTukeyFFT,
  computeAmplitudeSpectrum
} from '../src/signals/fftAnalyzer.js';

test('RulEstimator computes bounded health index and monotonic RUL forecast', () => {
  const estimator = new RulEstimator({ failureThresholdHI: 0.15, criticalRulCycles: 25 });

  const healthyHI = estimator.computeHealthIndex({ vibrationRms: 1.0, bearingTempC: 50, pressureDropBar: 0.4 });
  const degradedHI = estimator.computeHealthIndex({ vibrationRms: 5.5, bearingTempC: 88, pressureDropBar: 2.2 });
  assert.equal(healthyHI, 1.0);
  assert.ok(degradedHI >= 0 && degradedHI < 0.5);

  const history = [
    { cycle: 10, healthIndex: 0.90 },
    { cycle: 20, healthIndex: 0.80 },
    { cycle: 30, healthIndex: 0.70 },
    { cycle: 40, healthIndex: 0.60 }
  ];
  const forecast = estimator.predictRul(history);
  assert.equal(forecast.estimatedRulCycles, 45);
  assert.ok(forecast.confidenceInterval.p10PessimisticCycles <= forecast.estimatedRulCycles);
  assert.ok(forecast.estimatedRulCycles <= forecast.confidenceInterval.p90OptimisticCycles);
  assert.equal(forecast.healthStatus, ASSET_HEALTH_STATUS.MONITOR_ELEVATED);
});

test('RulEstimator triggers critical shutdown below failure threshold and guards short history', () => {
  const estimator = new RulEstimator();
  assert.throws(() => estimator.predictRul([{ cycle: 1, healthIndex: 0.9 }]), /At least 3/);

  const critical = estimator.predictRul([
    { cycle: 100, healthIndex: 0.30 },
    { cycle: 110, healthIndex: 0.22 },
    { cycle: 120, healthIndex: 0.14 }
  ]);
  assert.equal(critical.healthStatus, ASSET_HEALTH_STATUS.CRITICAL_SHUTDOWN_REQUIRED);
  assert.equal(critical.estimatedRulCycles, 0);
});

test('FFT analyzer detects BPFO bearing outer race fault at 1800 RPM', () => {
  const sampleRateHz = 2048;
  const N = 512;
  const rpm = 1800;
  const analyzer = new VibrationSpectralAnalyzer({ sampleRateHz, nominalRpm: rpm });
  const faultFreqs = analyzer.getBearingFaultFrequencies(rpm);
  assert.equal(faultFreqs.runningSpeed1X, 30);
  assert.ok(Math.abs(faultFreqs.bpfo - 107.36) < 0.5);

  const signal = Array.from({ length: N }, (_, i) => {
    const t = i / sampleRateHz;
    return 1.2 * Math.sin(2 * Math.PI * faultFreqs.runningSpeed1X * t) +
      4.1 * Math.sin(2 * Math.PI * faultFreqs.bpfo * t);
  });

  const report = analyzer.analyzeWaveform(signal, rpm, 2.5);
  assert.equal(report.severity, VIBRATION_SEVERITY.CRITICAL);
  assert.ok(report.anomalies.some((a) => a.type === BEARING_DEFECT_TYPES.BPFO));
  assert.ok(report.shaftFrequencyHz === 30);
  assert.ok(Array.isArray(report.envelopePeaks));

  const spectrum = computeAmplitudeSpectrum(signal, sampleRateHz);
  assert.equal(spectrum.frequencies.length, N / 2);
});

test('FFT analyzer detects carrier-modulated BPFO via Hilbert envelope spectrum', () => {
  const sampleRateHz = 2048;
  const N = 1024;
  const rpm = 1800;
  const bpfoHz = 107.36;
  const carrierHz = 520;
  const analyzer = new VibrationSpectralAnalyzer({ sampleRateHz, nominalRpm: rpm });

  const modulatedSignal = Array.from({ length: N }, (_, i) => {
    const t = i / sampleRateHz;
    return 3.5 * (1 + 0.9 * Math.cos(2 * Math.PI * bpfoHz * t)) * Math.sin(2 * Math.PI * carrierHz * t);
  });

  const report = analyzer.analyzeWaveform(modulatedSignal, rpm, 2.0);
  const bpfo = report.anomalies.find((a) => a.type === BEARING_DEFECT_TYPES.BPFO);
  assert.ok(bpfo);
  assert.equal(bpfo.detectionMethod, 'hilbert_envelope');
  assert.ok(bpfo.shaftOrder > 3.4 && bpfo.shaftOrder < 3.7);
});

test('FFT analyzer enforces power-of-2 and minimum sample counts', () => {
  assert.throws(() => cooleyTukeyFFT([1, 2, 3]), /power of 2/);
  const analyzer = new VibrationSpectralAnalyzer();
  assert.throws(() => analyzer.analyzeWaveform(new Array(16).fill(0)), /at least 64/);
});
