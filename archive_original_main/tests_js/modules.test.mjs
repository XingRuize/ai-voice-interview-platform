import {afterEach, beforeEach, describe, test} from 'node:test';
import assert from 'node:assert/strict';


class FakeClassList {
  constructor() { this.values = new Set(); }
  add(...values) { values.forEach(value => this.values.add(value)); }
  remove(...values) { values.forEach(value => this.values.delete(value)); }
  contains(value) { return this.values.has(value); }
}

class FakeElement {
  constructor(id = '') { this.id = id; this.reset(); }
  reset() {
    this.textContent = '';
    this.innerHTML = '';
    this.className = '';
    this.value = '';
    this.checked = false;
    this.disabled = false;
    this.hidden = false;
    this.dataset = {};
    this.classList = new FakeClassList();
    this.scrollTop = 0;
    this.scrollHeight = 100;
    this.currentTime = 0;
    this.onclick = null;
    this.onplay = null;
    this.onended = null;
    this.onerror = null;
  }
  focus() { this.focused = true; }
  play() { this.onplay?.(); return Promise.resolve(); }
  pause() { this.paused = true; }
}

class FakeMediaRecorder {
  static isTypeSupported() { return true; }
  constructor(stream, options = {}) {
    this.stream = stream;
    this.mimeType = options.mimeType || 'audio/webm';
    this.state = 'inactive';
  }
  start() { this.state = 'recording'; }
  stop() { this.state = 'inactive'; this.onstop?.(); }
}

function response(body, status = 200, headers = {}) {
  return {
    ok: status >= 200 && status < 300,
    status,
    text: async () => typeof body === 'string' ? body : JSON.stringify(body),
    headers: {get: name => headers[name] || headers[name.toLowerCase()] || null},
  };
}

const elements = new Map();
const element = id => {
  if (!elements.has(id)) elements.set(id, new FakeElement(id));
  return elements.get(id);
};
const storage = new Map();
const stream = {active: true, getTracks: () => [{stop() { this.stopped = true; }}]};

class FakeAudioContext {
  constructor() { this.state = 'running'; }
  resume() { this.state = 'running'; return Promise.resolve(); }
  createMediaStreamSource() { return {connect() {}, disconnect() {}}; }
  createAnalyser() {
    return {fftSize: 0, getByteTimeDomainData(samples) { samples.fill(128); }};
  }
}

class FakeAudio extends FakeElement {
  constructor(src) { super('audio'); this.src = src; }
}

globalThis.document = {
  querySelector: selector => element(selector),
  querySelectorAll: () => [],
};
globalThis.location = {protocol: 'http:', search: ''};
Object.defineProperty(globalThis, 'navigator', {
  configurable: true,
  value: {mediaDevices: {getUserMedia: async () => stream}},
});
globalThis.window = {AudioContext: FakeAudioContext, webkitAudioContext: FakeAudioContext};
globalThis.Audio = FakeAudio;
globalThis.MediaRecorder = FakeMediaRecorder;
globalThis.localStorage = {
  getItem: key => storage.has(key) ? storage.get(key) : null,
  setItem: (key, value) => storage.set(key, String(value)),
  removeItem: key => storage.delete(key),
};
globalThis.fetch = async () => response({ok: true});
globalThis.requestAnimationFrame = () => 1;
globalThis.cancelAnimationFrame = () => {};
globalThis.confirm = () => true;

const stateModule = await import('../public/js/state.mjs');
const apiModule = await import('../public/js/core/api-client.mjs');
const uiModule = await import('../public/js/core/ui.mjs');
const audioModule = await import('../public/js/audio/controller.mjs');
const interviewModule = await import('../public/js/interview/controller.mjs');
const adminModule = await import('../public/js/admin/controller.mjs');

const {state, resetState} = stateModule;

function session(overrides = {}) {
  return {
    session_id: 's1',
    participant_id: 'P1',
    core_index: 0,
    total_core_questions: 3,
    response_count: 0,
    responses: [],
    completed: false,
    is_demo: false,
    question: {id: 'q1', section: '测试', text: '请介绍一下', is_followup: false},
    ...overrides,
  };
}

beforeEach(() => {
  resetState();
  for (const item of elements.values()) item.reset();
  storage.clear();
  location.protocol = 'http:';
  location.search = '';
  globalThis.fetch = async () => response({ok: true});
});

afterEach(() => audioModule.releaseMicrophone());

describe('core modules', () => {
  test('state reset, escaping, request IDs and error type', () => {
    state.session = {changed: true};
    resetState({continuousMode: true});
    assert.equal(state.session, null);
    assert.equal(state.continuousMode, true);
    assert.equal(uiModule.escapeHtml(`<a x='1'>&"`), '&lt;a x=&#39;1&#39;&gt;&amp;&quot;');
    assert.ok(apiModule.requestId());
    const error = new apiModule.ApiRequestError('bad', {status: 503, retryable: true});
    assert.equal(error.status, 503);
    assert.equal(error.retryable, true);
  });

  test('API handles success, HTTP, network and file mode', async () => {
    globalThis.fetch = async () => response({value: 1, request_id: 'r1'}, 200, {'X-Request-Id': 'r1'});
    assert.equal((await apiModule.api('/api/test')).value, 1);
    globalThis.fetch = async () => response({error: 'server bad', request_id: 'r2'}, 503);
    await assert.rejects(apiModule.api('/api/test'), error => error.status === 503 && error.requestId === 'r2');
    globalThis.fetch = async () => { throw new TypeError('Failed to fetch'); };
    await assert.rejects(apiModule.api('/api/test'), error => error.code === 'NETWORK' && error.retryable);
    location.protocol = 'file:';
    await assert.rejects(apiModule.api('/api/test'), error => error.code === 'FILE_MODE');
  });

  test('health and continuous status update only their UI elements', async () => {
    globalThis.fetch = async () => response({services: {asr: true, tts: true, dialogue: true, dialogue_processor: 'gpu'}});
    await uiModule.checkHealth();
    assert.match(element('#serviceBadge').textContent, /GPU/);
    uiModule.setContinuousStatus('标题', '说明', 'listening');
    assert.equal(element('#continuousStatus').textContent, '标题');
    assert.match(element('#liveOrb').className, /listening/);
    uiModule.toast('提示', true);
    assert.equal(element('#toast').textContent, '提示');
  });
});

describe('participant and demo controller', () => {
  test('progress and message projection are pure with respect to the session', () => {
    state.session = session({core_index: 2, total_core_questions: 4, responses: [{
      question_text: '问题', corrected_text: '回答', dialogue_reason: '原因',
    }]});
    assert.equal(interviewModule.progress(), 50);
    assert.match(interviewModule.messagesHtml(), /问题/);
    assert.match(interviewModule.messagesHtml(), /回答/);
  });

  test('home, setup, regular rendering and completion', () => {
    interviewModule.home();
    assert.match(element('#app').innerHTML, /AI语音研究访谈平台/);
    interviewModule.setup();
    assert.match(element('#app').innerHTML, /匿名参与者编号/);
    state.session = session();
    interviewModule.renderInterview();
    assert.match(element('#app').innerHTML, /请介绍一下/);
    state.session = session({completed: true});
    interviewModule.renderInterview();
    assert.match(element('#app').innerHTML, /访谈已经完成/);
  });

  test('create, continue and demo endpoints update the session store', async () => {
    element('#participantId').value = 'P001';
    element('#consent').checked = true;
    globalThis.fetch = async path => response(session({session_id: path.includes('/sessions/') ? 'saved' : 'new'}), path === '/api/sessions' ? 201 : 200);
    await interviewModule.createSession();
    assert.equal(state.session.session_id, 'new');
    localStorage.setItem('activeInterviewSession', 'saved');
    await interviewModule.continueSession();
    assert.equal(state.session.session_id, 'saved');
    globalThis.fetch = async () => response(session({session_id: 'demo', is_demo: true}), 201);
    await interviewModule.createDemoSession();
    assert.equal(state.session.is_demo, true);
  });

  test('demo helpers and submissions use the constrained endpoints', async () => {
    state.session = session({is_demo: true});
    interviewModule.renderDemoInterview();
    interviewModule.fillDemoAnswer();
    assert.ok(element('#demoText').value);
    globalThis.fetch = async path => response(path.includes('live-cue')
      ? {cue: 'listening', text: '嗯，我在听。', reason: 'test'}
      : session({is_demo: true, core_index: 1}));
    await interviewModule.demoLiveCue();
    assert.equal(state.demoCues.length, 1);
    await interviewModule.submitDemoAnswer();
    assert.equal(state.demoCues.length, 0);
  });
});

describe('audio controller', () => {
  test('microphone, recording, pause and release are isolated', async () => {
    state.session = session();
    await audioModule.requestMicrophone();
    assert.equal(state.stream, stream);
    await audioModule.startContinuousRecording();
    assert.equal(state.mediaRecorder.state, 'recording');
    state.hasSpoken = true;
    audioModule.finishContinuousTurn();
    assert.equal(state.mediaRecorder.state, 'recording');
    state.continuousPaused = false;
    audioModule.toggleContinuousPause();
    assert.equal(state.continuousPaused, true);
    audioModule.releaseMicrophone();
    assert.equal(state.stream, null);
  });

  test('semantic recorder, cue, backchannel and monitor clean up', () => {
    state.session = session();
    state.stream = stream;
    state.continuousMode = true;
    state.mediaRecorder = new FakeMediaRecorder(stream, {mimeType: 'audio/webm'});
    state.mediaRecorder.start();
    audioModule.startSemanticRecorder();
    assert.equal(state.semanticRecorder.state, 'recording');
    audioModule.requestSemanticCue();
    assert.equal(state.semanticBusy, false);
    audioModule.playBackchannel('listening', {reason: 'test'});
    assert.equal(state.backchannels.length, 1);
    audioModule.startListeningMonitor();
    assert.equal(state.monitorFrame, 1);
    audioModule.stopListeningMonitor();
    assert.equal(state.monitorFrame, null);
  });

  test('upload retries retryable failures and preserves terminal failures', async () => {
    state.session = session();
    let attempts = 0;
    globalThis.fetch = async () => {
      attempts += 1;
      if (attempts < 2) return response({error: 'temporary'}, 503);
      return response({asr_text: '完成', duration_seconds: 1});
    };
    const result = await audioModule.uploadAudioWithRetry({blob: new Blob(['x']), encoded: '', uploadId: 'u1'});
    assert.equal(result.asr_text, '完成');
    assert.equal(attempts, 2);
    globalThis.fetch = async () => response({error: 'bad request'}, 400);
    await assert.rejects(
      audioModule.uploadAudioWithRetry({blob: new Blob(['x']), encoded: '', uploadId: 'u2'}),
      error => !error.retryable,
    );
  });

  test('successful continuous upload submits the answer and renders the next turn', async () => {
    state.session = session();
    state.continuousMode = true;
    state.pendingUpload = {
      blob: new Blob(['recording'], {type: 'audio/webm'}),
      encoded: '',
      uploadId: 'u3',
      uploadResult: {asr_text: '已经识别', duration_seconds: 1},
      responseCount: 0,
    };
    globalThis.fetch = async path => response(session({
      core_index: 1,
      question: {id: 'q2', section: '测试', text: '下一道问题', is_followup: false},
    }));

    await audioModule.sendPendingRecording();

    assert.equal(state.pendingUpload, null);
    assert.match(element('#app').innerHTML, /下一道问题/);
  });
});

describe('admin controller', () => {
  test('login, list and detail remain separate operations', async () => {
    adminModule.adminLogin();
    assert.match(element('#app').innerHTML, /研究人员后台/);
    globalThis.fetch = async path => response(path.includes('/session/')
      ? session({responses: [{question_text: 'Q', corrected_text: 'A'}]})
      : {sessions: [{session_id: 's1', participant_id: 'P1', created_at: 'now', response_count: 1}]});
    await adminModule.loadAdmin('2468');
    assert.match(element('#app').innerHTML, /P1/);
    await adminModule.showSession('2468', 's1');
    assert.match(element('#sessionDetail').innerHTML, /Q/);
  });
});
