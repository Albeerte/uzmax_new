const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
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

test('audio is forwarded by level without classifying motor tones or hiss', () => {
  const hum = Int16Array.from({length:640}, (_,i) => 1200 * Math.sin(i * Math.PI / 20));
  const hiss = Int16Array.from({length:640}, (_,i) => (i % 2 ? 900 : -900));
  for (const x of [hum,hiss]) {
    const gate = new VoiceGate();
    assert.equal(gate.frame(.024,40,x.buffer,false),null);
    const start = gate.frame(.024,40,x.buffer,false);
    assert.ok(start.start);
    assert.equal(start.frames.at(-1), x.buffer);
    let result;
    for (let i=0; i<18; i++) result=gate.frame(0,40,new ArrayBuffer(1280),false);
    assert.ok(result.end);
    assert.equal(Object.hasOwn(result, 'noisy'), false);
  }
});

test('a quieter new reply is not rejected because the previous turn was louder', () => {
  const gate = new VoiceGate();
  gate.frame(.09, 80, 1, false);
  assert.ok(gate.frame(0,720,2,false).end);
  assert.equal(gate.frame(.011,40,3,false),null);
  assert.ok(gate.frame(.011,40,4,false).start);
});

test('browser sends a full voice turn with no noise focus request or noise controls', () => {
  const html = fs.readFileSync(require.resolve('../uzmax_server/static/index.html'), 'utf8');
  assert.ok(!html.includes('id="gemini-focus"'));
  assert.ok(!html.includes('focus-status'));
  const source = html.slice(html.indexOf('function processMicFrame(samples)'), html.indexOf('function releaseMic()'));
  const messages = [], frames = [];
  const elements = new Map();
  const context = vm.createContext({
    VoiceGate, console,
    audioCtx: {sampleRate:16000},
    isAgentSpeaking:false, liveMode:true,
    document: {getElementById(id) {
      assert.notEqual(id, 'gemini-focus');
      assert.notEqual(id, 'focus-status');
      if (!elements.has(id)) elements.set(id, {style:{}});
      return elements.get(id);
    }},
    ws: {send(data) { if (typeof data === 'string') messages.push(JSON.parse(data)); else frames.push(data); }},
    downsampleTo16k: samples => samples,
    cancelPlayback() {}, micState() {}, setSttPreview() {}, releaseMic() {},
  });
  vm.runInContext(`const voiceGate = new VoiceGate(); let awaitingTranscript = false; ${source}`, context);
  vm.runInContext(`
    for (let i=0;i<2;i++) processMicFrame(new Float32Array(640).fill(.03));
    for (let i=0;i<18;i++) processMicFrame(new Float32Array(640));
  `, context);
  assert.deepEqual(messages, [{type:'start_speech',focus:false}, {type:'end_speech',focus:false}]);
  assert.equal(frames.length, 20);
  assert.equal(vm.runInContext('awaitingTranscript', context), true);
});

test('echo guard defaults interrupt off, releases mic during playback, and waits after playback', () => {
  const html = fs.readFileSync(require.resolve('../uzmax_server/static/index.html'), 'utf8');
  assert.ok(/<input type="checkbox" id="tgl-interrupt">/.test(html));
  assert.ok(html.includes('let liveMode = false, allowInterrupt = false;'));
  assert.ok(html.includes('else releaseMic();'));
  const snippet = html.slice(html.indexOf('function cancelPlayback()'), html.indexOf('function commitAssistantText()'));
  const timers = [];
  let started = 0;
  const ctx = vm.createContext({
    POST_PLAYBACK_COOLDOWN_MS: 650,
    liveMode: true,
    isListening: false,
    isAgentSpeaking: true,
    playingAudio: true,
    audioQ: [],
    browserSpeechSpeaking: false,
    awaitingTranscript: false,
    currentRespId: 'r1',
    ttsStreamEnded: true,
    llmStreamDone: true,
    pendingAutoListen: false,
    postPlaybackMicTimer: null,
    voiceGate: { reset() {} },
    stopAudioPlayback() {},
    setStreamText() {},
    micState() {},
    maybeAutoListen() { started++; },
    setTimeout(fn, ms) { timers.push({ fn, ms }); return timers.length; },
    clearTimeout() {},
  });
  vm.runInContext(snippet, ctx);
  vm.runInContext('finishAssistantPlayback()', ctx);
  assert.equal(started, 0);
  assert.equal(timers.length, 1);
  assert.equal(timers[0].ms, 650);
  timers[0].fn();
  assert.equal(started, 1);
});
