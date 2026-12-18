const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const html = fs.readFileSync(path.join(__dirname, '../uzmax_server/static/index.html'), 'utf8');
const source = html.slice(html.indexOf('// ── Movement'), html.indexOf('// ── Head'));

function fixture(fetch) {
  const elements = new Map();
  const context = vm.createContext({
    fetch, console, curSpeed: 15, robotConnected: { move: true },
    addLog() {}, showErr() {}, setDev() {},
    window: { addEventListener() {} },
    document: {
      getElementById(id) {
        if (!elements.has(id)) elements.set(id, { textContent: '', disabled: false });
        return elements.get(id);
      },
      querySelectorAll() { return []; },
      addEventListener() {},
    },
    setTimeout, clearTimeout,
    setInterval() { return 1; }, clearInterval() {},
  });
  vm.runInContext(source, context);
  return context;
}

const response = text => ({ json: async () => ({ ok: true, response: text, connected: true }) });

async function main() {
  const sent = [];
  let releaseSpeed;
  const context = fixture(async (_url, options) => {
    const command = JSON.parse(options.body).command;
    sent.push(command);
    if (command.startsWith('MOVE SPEED')) return new Promise(resolve => { releaseSpeed = () => resolve(response('OK:SPEED 15')); });
    return response('OK:STOP');
  });
  const start = vm.runInContext("startMove('MOVE BACK')", context);
  await new Promise(resolve => setImmediate(resolve));
  const stop = vm.runInContext('stopMove()', context);
  releaseSpeed();
  await Promise.all([start, stop]);
  assert.deepEqual(sent, ['MOVE SPEED 15', 'MOVE STOP'], 'A cancelled start must never send a later movement command');

  const status = vm.runInContext("parseAutoStatus('STATUS:VERSION=5;DISTANCE_MM=800;VALID=1;READY=1;AUTO=0;MOVING=0;REASON=IDLE')", context);
  assert.equal(status.distance, 800);
  assert.equal(status.ready, true);
  assert.equal(vm.runInContext("parseAutoStatus('STATUS:VERSION=4;DISTANCE_MM=800')", context), null);
  assert.equal(vm.runInContext("parseAutoStatus('STATUS:VERSION=5;DISTANCE_MM=NaN;VALID=1;READY=1;AUTO=0;MOVING=0')", context), null);
  assert.equal(vm.runInContext("parseAutoStatus('STATUS:VERSION=5;DISTANCE_MM=;VALID=1;READY=1;AUTO=0;MOVING=0')", context), null);
  assert.equal(vm.runInContext("parseAutoStatus('STATUS:VERSION=5;DISTANCE_MM=200;VALID=1;READY=1;AUTO=0;MOVING=0')", context), null);

  const autoSent = [];
  let releaseStatus;
  const auto = fixture(async (_url, options) => {
    const command = JSON.parse(options.body).command;
    autoSent.push(command);
    if (command === 'MOVE STATUS') return new Promise(resolve => {
      releaseStatus = () => resolve(response('STATUS:VERSION=5;DISTANCE_MM=800;VALID=1;READY=1;AUTO=0;MOVING=0;REASON=IDLE'));
    });
    return response('OK:STOP');
  });
  const pendingAuto = vm.runInContext('startAutoMove()', auto);
  await new Promise(resolve => setImmediate(resolve));
  const cancelAuto = vm.runInContext('stopMove()', auto);
  releaseStatus();
  await Promise.all([pendingAuto, cancelAuto]);
  assert.deepEqual(autoSent, ['MOVE STATUS', 'MOVE STOP'], 'Stopping during sensor checking must cancel the pending auto start');
  console.log('PASS · manual cancellation, auto cancellation, range telemetry validation');
}
main().catch(error => { console.error(error); process.exitCode = 1; });
