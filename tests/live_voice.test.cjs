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
    micCtx: {sampleRate:16000},
    isAgentSpeaking:false, liveMode:true, postPlaybackMicTimer:null,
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

test('echo guard keeps interrupt off with no switch, releases mic during playback, and waits after playback', () => {
  const html = fs.readFileSync(require.resolve('../uzmax_server/static/index.html'), 'utf8');
  assert.ok(!html.includes('tgl-interrupt'));
  assert.ok(!html.includes('Gapni bo‘lish'));
  assert.ok(!/allowInterrupt\s*=[^=]/.test(html.replace('let liveMode = false, allowInterrupt = false;', '')));
  assert.ok(html.includes('let liveMode = false, allowInterrupt = false;'));
  assert.ok(html.includes('else releaseMic();'));
  const snippet = html.slice(html.indexOf('function cancelPlayback()'), html.indexOf('function commitAssistantText()'));
  const timers = [];
  let started = 0;
  const ctx = vm.createContext({
    POST_PLAYBACK_COOLDOWN_MS: 650,
    audioCtx: {outputLatency: .1},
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
  assert.equal(timers[0].ms, 750);
  timers[0].fn();
  assert.equal(started, 1);
});

// Runs the shipped browser voice code against a simulated clock, speaker and room.
// `room(level)` is the microphone level caused by the robot's own delayed playback.
function liveRoom({interrupt = false, latency = .02, echo = 0} = {}) {
  const html = fs.readFileSync(require.resolve('../uzmax_server/static/index.html'), 'utf8');
  const source = html.slice(html.indexOf('let ws = null, audioCtx'), html.indexOf('function chatMsg(role'));
  let now = 0, openMics = 0, visitor = 0;
  const jobs = [], sent = [], played = [], contexts = [], elements = new Map();
  const later = (fn, ms) => { const job = {at: now + ms, fn}; jobs.push(job); return job; };
  const speakerLevel = at => {
    const source = played.find(s => at >= s.from && at < s.to);
    return source ? source.level : 0;
  };
  class FakeAudioContext {
    constructor(options) {
      Object.assign(this, {sampleRate:48000, state:'running', destination:{}, outputLatency:latency,
        baseLatency:.1, options, speaks:false, listens:false});
      contexts.push(this);
    }
    async close() { this.state = 'closed'; }
    get currentTime() { return now / 1000; }
    createBuffer(_, length, rate) {
      const data = new Float32Array(length);
      return {duration: length / rate, getChannelData: () => data};
    }
    createBufferSource() {
      this.speaks = true;
      const source = {
        connect: node => node,
        start(at) {
          source.from = at * 1000;
          source.to = source.from + source.buffer.duration * 1000;
          source.level = Math.abs(source.buffer.getChannelData()[0]);
          played.push(source);
          source.job = later(() => source.onended?.(), source.to - now);
        },
        stop() { source.to = Math.min(source.to, now); source.job.dead = true; },
      };
      return source;
    }
    createAnalyser() {
      return {fftSize:2048, connect: node => node, getFloatTimeDomainData: out => out.fill(speakerLevel(now))};
    }
    createGain() { return {gain:{}, connect() {}, disconnect() {}}; }
    createBiquadFilter() { return {frequency:{}, connect: node => node}; }
    createMediaStreamSource() { return {connect: node => node, disconnect() {}}; }
    createScriptProcessor(size) {
      this.listens = true;
      const node = {connect() {}, disconnect() { node.dead = true; }};
      const frameMs = size / 48;
      const tick = () => {
        if (node.dead) return;
        const level = Math.max(.001, visitor, speakerLevel(now - latency * 1000) * echo);
        node.onaudioprocess?.({inputBuffer:{getChannelData: () => new Float32Array(size).fill(level)}});
        later(tick, frameMs);
      };
      later(tick, frameMs);
      return node;
    }
  }
  class FakeSocket {
    constructor() { this.readyState = 1; }
    send(data) { if (typeof data === 'string') sent.push({at: now, ...JSON.parse(data)}); }
  }
  FakeSocket.OPEN = 1;
  const context = vm.createContext({
    console, VoiceGate, AudioContext: FakeAudioContext, WebSocket: FakeSocket, WS_ORIGIN: 'robot',
    location: {protocol:'http:'}, window: {}, performance: {now: () => now},
    atob: text => Buffer.from(text, 'base64').toString('latin1'),
    setTimeout: later, clearTimeout: job => { if (job) job.dead = true; },
    document: {getElementById(id) {
      if (!elements.has(id)) elements.set(id, {
        style:{}, textContent:'', value:'uz-UZ', setAttribute() {},
        classList:{add() {}, remove() {}, contains: () => false},
      });
      return elements.get(id);
    }},
    navigator: {mediaDevices:{async getUserMedia() {
      openMics++;
      const track = {stop() { openMics--; }};
      return {getTracks: () => [track], getAudioTracks: () => [track]};
    }}},
    HospitalUI: {resetChat() {}, renderGuidance() {}, onGuidance() {}},
    chatMsg() {}, updateDirectionVitals() {}, disableUnavailableMicrophone() {},
    downsampleTo16k: samples => samples,
    registrationSessionId: null, activeKnownPersonId: null, faceIdentityRevision: 0,
  });
  vm.runInContext(`${source}\nliveMode = true; allowInterrupt = ${interrupt}; wsInit(); ws.onopen();`, context);
  const settle = async () => { for (let i = 0; i < 12; i++) await Promise.resolve(); };
  const receive = async message => {
    await vm.runInContext('ws', context).onmessage({data: JSON.stringify(message)});
    await settle();
  };
  const room = {
    receive, contexts, played,
    openMics: () => openMics,
    heard: () => sent.filter(message => message.type === 'start_speech').map(message => message.at),
    visitorSpeaks: level => { visitor = level; },
    robotSpeaking: () => vm.runInContext('isAgentSpeaking', context),
    async run(ms) {
      const end = now + ms;
      await settle();
      for (;;) {
        const job = jobs.filter(j => !j.dead && j.at <= end).sort((a, b) => a.at - b.at)[0];
        if (!job) break;
        jobs.splice(jobs.indexOf(job), 1);
        now = Math.max(now, job.at);
        job.fn();
        await settle();
      }
      now = end;
    },
    // Half-second chunks: quiet and loud syllables, as in real speech.
    async robotAnswers(levels) {
      await receive({type:'response_started', response_id:1});
      for (const level of levels) {
        const pcm = new Int16Array(12000).fill(level * 32767);
        await receive({type:'tts_chunk', response_id:1, sample_rate:24000,
          audio: Buffer.from(pcm.buffer).toString('base64')});
      }
      await receive({type:'llm_done', response_id:1, text:'Javob'});
      await receive({type:'tts_end', response_id:1});
      await receive({type:'ready_to_listen'});
    },
  };
  return room;
}
const ANSWER = [.08, .12, .05, .15, .09, .16, .06, .14];

test('with interruption on, the robot does not stop on its own loudspeaker', async () => {
  for (const latency of [.02, .3]) for (const echo of [.3, .6, 1]) {
    const room = liveRoom({interrupt:true, latency, echo});
    await room.run(300);
    await room.robotAnswers(ANSWER);
    await room.run(3500);
    assert.deepEqual(room.heard(), [], `latency ${latency}, echo ${echo}`);
    assert.equal(room.robotSpeaking(), true);
    await room.run(4000);
    assert.deepEqual(room.heard(), [], `tail: latency ${latency}, echo ${echo}`);
    assert.equal(room.openMics(), 1);
  }
});

test('with interruption on, a visitor speaking clearly over the robot still stops it', async () => {
  const room = liveRoom({interrupt:true, echo:.3});
  await room.run(300);
  await room.robotAnswers(ANSWER);
  await room.run(2000);
  room.visitorSpeaks(.2);
  await room.run(500);
  assert.equal(room.heard().length, 1);
  assert.equal(room.robotSpeaking(), false);
});

test('the microphone comes back after the server cancels an answer or a cooldown', async () => {
  for (const moment of [1500, 4300]) {
    const room = liveRoom({echo:.6});
    await room.run(300);
    await room.robotAnswers(ANSWER);
    await room.run(moment);
    assert.equal(room.openMics(), 0);
    await room.receive({type:'interrupt', reset_input:true});
    await room.run(1500);
    assert.equal(room.openMics(), 1, `interrupt at ${moment} ms`);
    assert.deepEqual(room.heard(), []);
    room.visitorSpeaks(.05);
    await room.run(500);
    assert.equal(room.heard().length, 1);
  }
});

test('a slow speaker output does not leak the end of an answer into the microphone', async () => {
  const room = liveRoom({latency:.9, echo:.6});
  await room.run(300);
  await room.robotAnswers(ANSWER);
  await room.run(8000);
  assert.deepEqual(room.heard(), []);
  assert.equal(room.openMics(), 1);
});

test('speech uses a large speaker buffer and has the sound device to itself', async () => {
  const room = liveRoom({echo:.6});
  await room.run(300);
  const open = () => room.contexts.filter(ctx => ctx.state !== 'closed');
  assert.equal(open().filter(ctx => ctx.listens).length, 1);
  await room.robotAnswers(ANSWER);
  await room.run(2000);
  assert.equal(room.robotSpeaking(), true);
  assert.equal(open().length, 1, 'only the speech context may stay open while the robot talks');
  assert.ok(open()[0].speaks && !open()[0].listens);
  // The browser default is about 10 ms, which a busy Raspberry Pi cannot keep filled.
  assert.ok(open()[0].options.latencyHint >= .1);
  await room.run(6000);
  const mic = open().filter(ctx => ctx.listens);
  assert.equal(mic.length, 1, 'the microphone context comes back after the answer');
  assert.equal(mic[0].options.latencyHint, undefined);
});

test('speech is scheduled beyond the buffer being rendered so sentences never overlap', async () => {
  const room = liveRoom();
  await room.run(300);
  await room.robotAnswers(ANSWER);
  assert.ok(room.played[0].from >= 300 + 100, `first sound at ${room.played[0].from} ms`);
  await room.run(8000);
  assert.equal(room.played.length, ANSWER.length);
  for (let i = 1; i < room.played.length; i++)
    assert.ok(Math.abs(room.played[i].from - room.played[i - 1].to) < 1);
});
