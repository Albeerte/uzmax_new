const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { test } = require('node:test');

const html = fs.readFileSync(path.join(__dirname, '../uzmax_server/static/index.html'), 'utf8');
const script = [...html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)].map(match => match[1]).join('\n');
new vm.Script(script);
const between = (start, end) => script.slice(script.indexOf(start), script.indexOf(end));

function faceSession() {
  const elements = new Map();
  const sent = [];
  let now = 10000;
  const context = vm.createContext({
    console,
    Date: { now: () => now },
    document: { getElementById: id => {
      if (!elements.has(id)) elements.set(id, {
        textContent: '', style: {}, classList: { contains: () => false },
      });
      return elements.get(id);
    } },
    location: { protocol: 'http:' },
    WebSocket: class {
      send(message) { sent.push(JSON.parse(message)); }
    },
    setWS() {}, chatMsg() {}, enableLiveConversation() {},
    updatePersonVitals() {}, patientThermalPayload: () => null,
    sendChatJson: message => sent.push(message),
  });
  vm.runInContext(`
    let ws, liveMode = false, allowInterrupt = false, pendingChatMessages = [];
    const WS_ORIGIN = 'localhost';
    ${between('let faceEnabled = false', 'function faceBoxKey')}
    function drawFaceBoxes() {}
    ${between('function faceSampleScore', 'async function resetFaceId')}
    ${between('async function runFaceIdentify', '// Fast path:')}
    ${between('function wsInit()', 'function setWS(')}
    faceEnabled = true;
    wsInit();
  `, context);
  return { context, sent, elements, run: code => vm.runInContext(code, context), tick: ms => { now += ms; } };
}

test('registration updates the displayed name and discards an in-flight unknown result', async () => {
  const session = faceSession();
  let release;
  session.context.fetch = () => new Promise(resolve => { release = resolve; });
  const request = session.run('runFaceIdentify("image")');
  await session.run(`ws.onmessage({data: JSON.stringify({
    type: 'patient_registered', person: {person_id: 'patient-1', full_name: 'Xarilov Jamshid'}
  })})`);
  release({ json: async () => ({ faces: [{ status: 'unknown', snapshot_path: 'stale.jpg' }] }) });
  await request;
  assert.equal(session.elements.get('p-name').textContent, 'Xarilov Jamshid');
  assert.equal(session.run('activeKnownPersonId'), 'patient-1');
  assert.equal(session.run('pendingUnknownFace'), false);
  assert.equal(session.sent.length, 0);
});

test('brief unknown frames retain the conversation; a sustained new face starts onboarding', () => {
  const session = faceSession();
  session.run(`notifyFaceIdentity({status: 'known', person: {person_id: 'patient-1', full_name: 'Xarilov Jamshid'}})`);
  session.sent.length = 0;
  session.run(`notifyFaceIdentity({status: 'unknown', snapshot_path: 'new.jpg'})`);
  session.tick(1000);
  session.run(`notifyFaceIdentity({status: 'unknown', snapshot_path: 'new2.jpg'})`);
  assert.equal(session.sent.length, 0);
  assert.equal(session.run('activeKnownPersonId'), 'patient-1');
  session.tick(2500);
  session.run(`notifyFaceIdentity({status: 'unknown', snapshot_path: 'new3.jpg'})`);
  assert.equal(session.run('activeKnownPersonId'), null);
  assert.equal(session.sent[0].type, 'face_identity');
  assert.ok(session.sent[0].pending_registration);
});

test('a reconnected chat receives fresh face identity and an absent face clears it', () => {
  const session = faceSession();
  const known = `notifyFaceIdentity({status: 'known', person: {person_id: 'patient-1', full_name: 'Xarilov Jamshid'}})`;
  session.run(known);
  session.sent.length = 0;
  session.run('ws.onopen()');
  session.run(known);
  assert.equal(session.sent.filter(message => message.type === 'face_identity').length, 1);
  session.tick(2000);
  session.run(`notifyFaceIdentity({status: 'no_face'})`);
  assert.equal(session.run('activeKnownPersonId'), null);
  assert.equal(session.run('activeKnownPerson'), null);
  assert.equal(session.sent.at(-1).type, 'person_left');
});

test('live STT updates stay visible after final and reset on the next turn', async () => {
  const session = faceSession();
  session.context.micState = () => {};
  await session.run(`ws.onmessage({data: JSON.stringify({type:'stt_ready'})})`);
  assert.equal(session.elements.get('stt-status').textContent, 'Tinglanyapti');
  await session.run(`ws.onmessage({data: JSON.stringify({type:'stt_partial',text:'Assalomu'})})`);
  assert.equal(session.elements.get('stt-partial').textContent, 'Assalomu');
  assert.equal(session.elements.get('stt-status').textContent, 'Jonli');
  await session.run(`ws.onmessage({data: JSON.stringify({type:'stt_final',text:'Assalomu alaykum.'})})`);
  assert.equal(session.elements.get('stt-partial').textContent, 'Assalomu alaykum.');
  assert.equal(session.elements.get('stt-status').textContent, 'Yakuniy');
  await session.run(`ws.onmessage({data: JSON.stringify({type:'stt_ready'})})`);
  assert.equal(session.elements.get('stt-partial').textContent, 'Tinglanyapti...');
});

function cameraSession() {
  const session = faceSession();
  const timers = [];
  session.context.clearTimeout = () => {};
  session.context.setTimeout = callback => { timers.push(callback); return timers.length; };
  session.context.navigator = { mediaDevices: {} };
  session.run(between('function cameraErrorMessage', "document.getElementById('tgl-face').addEventListener"));
  session.run(between('function captureFaceFrameB64', '// Heavy path:'));
  session.run(between('async function detectFace(', "const DEVS ="));
  return {...session, timers};
}

test('a camera opened after being switched off is released without starting detection', async () => {
  const session = cameraSession();
  let release;
  let stops = 0;
  session.context.navigator.mediaDevices.getUserMedia = () => new Promise(resolve => { release = resolve; });
  const start = session.run('startFaceCamera()');
  session.run('stopFaceCamera()');
  release({getTracks: () => [{stop: () => { stops++; }}]});
  await start;
  assert.equal(stops, 1);
  assert.equal(session.run('faceEnabled'), false);
  assert.equal(session.run('faceCamSt'), null);
  assert.equal(session.timers.length, 0);
});

test('turning on the camera after introducing yourself preserves registration', async () => {
  const session = cameraSession();
  session.run("faceEnabled = false; registrationSessionId = 'intake';");
  session.context.navigator.mediaDevices.getUserMedia = async () => new Promise(() => {});
  session.run('startFaceCamera()');
  assert.equal(session.run('registrationSessionId'), 'intake');
  assert.equal(session.sent.some(m => m.type === 'person_left'), false);
});

test('busy camera and playback failures leave no stream or checked toggle', async () => {
  const session = cameraSession();
  session.context.navigator.mediaDevices.getUserMedia = async () => {
    throw Object.assign(new Error('Device in use'), {name: 'NotReadableError'});
  };
  await session.run('startFaceCamera()');
  assert.match(session.elements.get('p-sub').textContent, /boshqa dasturda band/);
  assert.equal(session.elements.get('tgl-face').checked, false);
  let stops = 0;
  session.context.navigator.mediaDevices.getUserMedia = async () => ({
    getTracks: () => [{stop: () => { stops++; }}],
  });
  session.elements.get('face-video').play = async () => { throw new Error('Playback failed'); };
  await session.run('startFaceCamera()');
  assert.equal(stops, 1);
  assert.equal(session.run('faceCamSt'), null);
  assert.equal(session.elements.get('face-video').srcObject, null);
  assert.equal(session.elements.get('tgl-face').checked, false);
});

test('detection waits for video frames and keeps retrying after a capture error', async () => {
  const session = cameraSession();
  session.elements.set('face-video', {readyState: 0, videoWidth: 0, videoHeight: 0});
  await session.run('detectFace()');
  assert.equal(session.timers.length, 1);
  session.run('captureFaceFrameB64 = () => { throw new Error("Frame not ready"); }');
  session.context.console = {warn() {}};
  await session.timers[0]();
  assert.equal(session.timers.length, 2);
  session.run('stopFaceCamera()');
  await session.timers[1]();
  assert.equal(session.timers.length, 2);
});

test('microphone denial stops automatic voice retries without disabling the camera', () => {
  const session = faceSession();
  session.context.micState = () => {};
  session.run('let microphoneAutoBlocked = false, pendingAutoListen = true; liveMode = true;');
  session.run(between('function enableLiveConversation', 'function sendChatJson'));
  session.run(between('function disableUnavailableMicrophone', "document.getElementById('tgl-live').addEventListener"));
  session.run('disableUnavailableMicrophone({name: "NotAllowedError"}); enableLiveConversation();');
  assert.equal(session.run('liveMode'), false);
  assert.equal(session.run('pendingAutoListen'), false);
  assert.equal(session.run('faceEnabled'), true);
  assert.match(session.elements.get('stt-partial').textContent, /ruxsat berilmagan/);
  assert.equal(session.sent.filter(message => message.live_mode === true).length, 0);
});

test('collapsible nav menu, inline SVG icons, and autostart toggle are wired cleanly', () => {
  assert.match(html, /id="nav-menu-btn"[\s\S]*?aria-controls="nav-menu"[\s\S]*?popovertarget="nav-menu"/);
  assert.match(html, /<\/button>\s*<div id="nav-menu" class="nav-menu-panel" popover="auto">/);
  assert.ok(html.includes('id="tgl-autostart"'));
  assert.ok(html.includes('id="nav-current-page"'));
  for (const glyph of ['🤖', '🏥', '🕹', '⚙️', '📷', '🌡', '📡', '💬', '🎙', '📝', '📋', '👤', '😊']) {
    assert.equal(html.includes(glyph), false, `unexpected emoji glyph: ${glyph}`);
  }
  const navElements = new Map();
  const listeners = new Map();
  const navCtx = vm.createContext({
    document: {
      querySelectorAll: () => [],
      addEventListener(type, fn) { listeners.set(type, fn); },
      getElementById: id => {
        if (!navElements.has(id)) navElements.set(id, {
          textContent: '',
          _classes: new Set(),
          classList: {
            add(c) { this._classes?.add(c); },
            remove(c) { this._classes?.delete(c); },
            toggle(c) { if (this._classes?.has(c)) { this._classes.delete(c); return false; } this._classes?.add(c); return true; },
            contains(c) { return !!this._classes?.has(c); },
          },
          setAttribute(k, v) { this[k] = v; },
          removeAttribute(k) { delete this[k]; },
          addEventListener() {},
          contains: () => false,
          focus() {},
        });
        const el = navElements.get(id);
        el.classList._classes = el._classes;
        return el;
      },
    },
    loadPatients() {}, loadDoctorsQueue() {}, HospitalUI: { load: async () => {} },
  });
  vm.runInContext(between('const PAGE_LABELS =', 'function setMedicalView('), navCtx);
  navElements.get('nav-menu').classList.add('is-open');
  vm.runInContext("showPage('settings')", navCtx);
  assert.equal(navElements.get('tab-settings')['aria-current'], 'page');
  assert.equal(navElements.get('nav-current-page').textContent, 'Settings');
  assert.equal(navElements.get('nav-menu').classList.contains('is-open'), false);
  assert.equal(navElements.get('nav-menu-btn')['aria-expanded'], 'false');
});

test('camera retries with basic constraints and shows placeholder retry UI on error', async () => {
  const session = cameraSession();
  const calls = [];
  session.context.navigator.mediaDevices.getUserMedia = async constraints => {
    calls.push(constraints);
    if (calls.length === 1) throw Object.assign(new Error('Unsupported resolution'), {name: 'OverconstrainedError'});
    return {getTracks: () => [{stop() {}, addEventListener() {}}], getVideoTracks: () => [{addEventListener() {}}]};
  };
  session.elements.set('face-video', {srcObject: null, play: async () => {}});
  session.context.initLocalFaceDetector = () => {};
  session.context.detectFace = () => {};
  await session.run('startFaceCamera()');
  assert.equal(calls.length, 2);
  assert.equal(calls[1].video, true);
  assert.equal(session.elements.get('cam-placeholder').hidden, true);
  assert.match(html, /id="cam-placeholder"/);
  assert.match(html, /id="cam-retry-btn"/);
  assert.match(html, /id="cam-controls" hidden/);
  assert.match(html, /id="cam-ctrl-btn"[\s\S]*?aria-controls="cam-controls"/);
  session.run("setFaceUi('error', null, 'Denied')");
  assert.equal(session.elements.get('person-row').style.display, 'none');
  session.run("setFaceUi('known', {full_name:'Ali Valiyev'})");
  assert.equal(session.elements.get('person-row').style.display, 'flex');
});
