import test from 'node:test';
import assert from 'node:assert/strict';

import {
  fallbackAssets,
  resolveAssetClass,
  computeLocalRulPrediction
} from '../src/services/api.js';

test('fallbackAssets contains 5 valid assets covering all severity tiers', () => {
  assert.equal(fallbackAssets.length, 5);
  const statuses = new Set(fallbackAssets.map((a) => a.maintenance_status));
  assert.ok(statuses.has('CRITICAL_ALERT'));
  assert.ok(statuses.has('DEGRADED_WARNING'));
  assert.ok(statuses.has('HEALTHY_NOMINAL'));
});

test('resolveAssetClass maps equipment types accurately', () => {
  assert.equal(resolveAssetClass('Industrial Gas Turbofan Unit 4', 'ASSET-TURBINE-04'), 'gas_turbine');
  assert.equal(resolveAssetClass('5-Axis CNC Milling Spindle', 'ASSET-CNC-101'), 'cnc_spindle');
  assert.equal(resolveAssetClass('High-Pressure Hydraulic Feed Pump', 'ASSET-PUMP-209'), 'hydraulic_pump');
  assert.equal(resolveAssetClass('Centrifugal Gas Compressor', 'ASSET-COMP-88'), 'gas_compressor');
  assert.equal(resolveAssetClass('Heavy Induction Drive Motor 250kW', 'ASSET-MOTOR-55'), 'induction_motor');
});

test('computeLocalRulPrediction calibrates turbine warning, oil starvation, and healthy none attribution', () => {
  const turbine = fallbackAssets.find((a) => a.asset_id === 'ASSET-TURBINE-04');
  const turbinePred = computeLocalRulPrediction(turbine);
  assert.equal(turbinePred.asset_class_applied, 'gas_turbine');
  assert.equal(turbinePred.maintenance_status, 'DEGRADED_WARNING');
  assert.equal(turbinePred.primary_anomalous_feature, 'temperature_c');

  const motor = fallbackAssets.find((a) => a.asset_id === 'ASSET-MOTOR-55');
  const motorPred = computeLocalRulPrediction(motor);
  assert.equal(motorPred.maintenance_status, 'HEALTHY_NOMINAL');
  assert.equal(motorPred.primary_anomalous_feature, 'none');

  const starvationPred = computeLocalRulPrediction({
    asset_type: 'hydraulic_pump',
    temperature_c: 64.0,
    vibration_rms_g: 1.2,
    bearing_pressure_bar: 2.0,
    acoustic_emission_db: 46.0,
    oil_contamination_ppm: 10
  });
  assert.equal(starvationPred.pressure_starvation_detected, true);
  assert.equal(starvationPred.primary_anomalous_feature, 'bearing_pressure_bar');
  assert.ok(starvationPred.failure_probability_pct > 50);

  const wireFault = computeLocalRulPrediction({
    asset_type: 'cnc_spindle',
    temperature_c: 60.0,
    vibration_rms_g: 5.5,
    bearing_pressure_bar: 15.0,
    acoustic_emission_db: 45.0,
    oil_contamination_ppm: 10
  });
  assert.equal(wireFault.sensor_fault_suspected, true);
  assert.equal(wireFault.maintenance_status, 'SENSOR_FAULT_SUSPECTED');
  assert.equal(wireFault.requires_human_review, true);
});
