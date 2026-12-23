// node --test tests/test_valve_batteries.cjs
const test = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {runInNewContext} = require('node:vm');

// Exercise the real worker without starting a Matter fabric or reading home credentials.
function fixture(serial = 'VA00001234') {
  let now = 0;
  const power = {isAttributeSupportedByName: name => name === 'batChargeLevel'};
  const node = {
    isConnected: true, remoteInitializationDone: true,
    getRootClusterClient: cluster => cluster === 'power' ? power : {getSerialNumberAttribute: () => serial},
    getDeviceById: () => ({getClusterClient: () => ({getLocalTemperatureAttribute: () => 2050})})
  };
  class CommissioningController {
    start() { return new Promise(() => {}); }
    getCommissionedNodes() { return [1]; }
    getNode() { return node; }
  }
  const deps = {
    CommissioningController, PowerSourceCluster: 'power',
    Environment: {default: {vars: {set() {}}}}, Logger: {}, LogLevel: {}
  };
  const worker = require.resolve('../casa_control/matter_worker.cjs');
  const read = runInNewContext(readFileSync(worker, 'utf8') + '\nreading', {
    __dirname, Date: {now: () => now},
    process: {env: {}, on() {}, umask() {}, stdout: {write() {}}},
    require(name) {
      if (name === 'node:module') return {createRequire: () => () => deps};
      if (name === 'node:fs') return {
        existsSync: () => false,
        readFileSync: () => JSON.stringify({nodes: {1: {serial_number: serial}}})
      };
      return require(name);
    }
  });
  return {power, refresh: () => read('1', true), advance: ms => { now += ms; }};
}

test('native charge levels, no inferred percentage, cache expires after 15 minutes', async () => {
  const {power, refresh, advance} = fixture();
  let reads = 0;
  power.getBatChargeLevelAttribute = () => reads++;
  for (const expected of ['ok', 'warning', 'critical']) {
    const state = await refresh();
    assert.equal(state.battery_level, expected);
    assert.equal(state.battery_percent, null);
    advance(899999);
    assert.equal((await refresh()).battery_level, expected);
    advance(1);
  }
  assert.equal(reads, 3);
});

test('invalid levels and read errors preserve temperature and valid half-percent values', async () => {
  const {power, refresh} = fixture();
  power.isAttributeSupportedByName = () => true;
  power.getBatChargeLevelAttribute = () => 255;
  power.getBatPercentRemainingAttribute = () => 255;
  const state = await refresh();
  assert.equal(state.battery_level, null);
  assert.equal(state.battery_percent, null);
  power.getBatChargeLevelAttribute = () => { throw Error('offline'); };
  power.getBatPercentRemainingAttribute = () => 19;
  const next = await refresh();
  assert.equal(next.temperature_c, 20.5);
  assert.equal(next.battery_percent, 9.5);
});

test('room sensor is excluded', async () => {
  const {power, refresh} = fixture('SU00001234');
  power.getBatChargeLevelAttribute = () => 2;
  assert.equal((await refresh()).battery_level, undefined);
});
