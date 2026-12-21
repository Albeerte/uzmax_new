const { test } = require('node:test');
const assert = require('node:assert/strict');
const VoiceGate = require('../uzmax_server/static/voice-gate.js');

test('silence stays local, short replies keep their onset and end after a natural pause', () => {
  const gate = new VoiceGate();
  for (let i=0; i<600; ++i) assert.equal(gate.frame(.002, 40, i, false), null);
  assert.equal(gate.frame(.055, 40, 'ha', false), null);
  const turn = gate.frame(.052, 40, 'a', false);
  assert.ok(turn.start);
  assert.deepEqual(turn.frames.slice(-2), ['ha', 'a']);
  assert.ok(turn.frames.length <= 8);
  for (let i=0; i<14; ++i) assert.ok(!gate.frame(.002, 40, i, false).end);
  assert.ok(gate.frame(.002, 160, 15, false).end);
  assert.equal(gate.frame(0, 40, 16, false), null);
});

test('ignore low playback bleed and isolated spikes but interrupt on sustained speech', () => {
  const gate = new VoiceGate();
  for (let i=0; i<70; ++i) assert.equal(gate.frame(.015, 40, i, true), null);
  assert.equal(gate.frame(.08, 40, 71, true), null);
  assert.equal(gate.frame(.01, 40, 72, true), null);
  for (let i=0; i<3; ++i) assert.equal(gate.frame(.08, 40, i, true), null);
  const turn = gate.frame(.08, 40, 3, true);
  assert.ok(turn.start);
  assert.deepEqual(turn.frames.slice(-4), [0,1,2,3]);
  gate.reset();
  assert.equal(gate.active, false);
  assert.equal(gate.frame(0, 40, 5, false), null);
});

test('a bounded turn survives a pause mid-sentence and cannot run forever', () => {
  const gate = new VoiceGate();
  assert.ok(gate.frame(.08, 85, 0, false).start);
  assert.ok(!gate.frame(0, 500, 1, false).end);
  assert.ok(!gate.frame(.08, 85, 2, false).end);
  assert.ok(!gate.frame(0, 500, 3, false).end);
  assert.ok(gate.frame(.08, 23000, 4, false).end);
  assert.equal(gate.active, false);
});

test('a breath after a long phrase does not split the request', () => {
  const gate = new VoiceGate();
  gate.frame(.06, 80, 0, false);
  for (let i=0; i<65; i++) gate.frame(.05, 40, i, false);
  for (let i=0; i<20; i++) assert.ok(!gate.frame(0, 40, i, false).end);
  assert.ok(!gate.frame(.06, 80, 99, false).start);
  assert.ok(gate.frame(0, 960, 100, false).end);
});
