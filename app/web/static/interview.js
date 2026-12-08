// Participant page: microphone (16 kHz int16 frames) -> websocket -> interviewer speech (24 kHz) playback.
'use strict';
const S = {
  ws: null, ctx: null, stream: null, src: null, node: null, out: null, an: null, eg: null,
  epoch: 0, nextT: 0, delay: 0.3, sources: new Set(), live: false, ended: null, exiting: false, exitTimer: 0,
  item: 1, total: 0, ready: false, wake: null, mic: 0, lvS: 0, micS: 0, st: '', lastSp: 0, heard: false,
  base: null,     // page clock minus audio clock (s): capture time of a frame = its audio-clock time + base (onFrame)
};
const NB = 13;
const SHAPE = Array.from({ length: NB }, (_, i) => 0.35 + 0.65 * Math.sin(Math.PI * (i + 0.5) / NB));

function show(id) {
  document.querySelectorAll('.screen').forEach(e => { e.hidden = e.id !== id; });
  $('#topActions').hidden = ['s-live', 's-connecting', 's-saving', 's-queue', 's-turn'].includes(id);
  window.scrollTo(0, 0);
}
function initBars(el) { el.innerHTML = '<i></i>'.repeat(NB); }
function setBars(el, lv) {
  const bs = el.children;
  for (let i = 0; i < bs.length; i++) bs[i].style.height = (16 + 84 * lv * SHAPE[i] * (0.7 + 0.3 * Math.random())).toFixed(0) + '%';
}
function level(rms) { const db = 20 * Math.log10(rms + 1e-7); return Math.max(0, Math.min(1, (db + 55) / 40)); }

// ---------- audio ----------
async function ensureAudio() {
  if (!window.isSecureContext || !navigator.mediaDevices || !window.AudioWorkletNode)
    throw new Error('当前的连接方式下，浏览器不允许使用麦克风（需要安全连接）。请联系研究团队。');
  if (!S.ctx) {
    const AC = window.AudioContext || window.webkitAudioContext;
    S.ctx = new AC({ latencyHint: 'interactive' });
    // the audio clock stands still while the browser suspends audio: measure the offset afresh when it runs again
    S.ctx.addEventListener('statechange', () => { if (S.ctx.state === 'running') S.base = null; });
    // ?v=: Cloudflare tells browsers to keep static files 4 hours; a new version needs a new address (the page is no-store)
    await S.ctx.audioWorklet.addModule('/static/capture-worklet.js?v=20261208');
    S.out = S.ctx.createGain();
    S.an = S.ctx.createAnalyser(); S.an.fftSize = 1024;
    S.out.connect(S.an); S.an.connect(S.ctx.destination);
  }
  if (S.ctx.state !== 'running') await S.ctx.resume();
  if (!S.stream) {
    try {
      S.stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    } catch (e) {
      if (e && e.name === 'NotAllowedError') throw new Error('麦克风权限被拒绝了。请在浏览器的网站设置中允许使用麦克风，然后刷新页面。');
      if (e && e.name === 'NotFoundError') throw new Error('没有找到麦克风设备，请检查耳机或麦克风是否已连接。');
      throw new Error('无法打开麦克风：' + (e && e.message ? e.message : e));
    }
    S.src = S.ctx.createMediaStreamSource(S.stream);
    S.node = new AudioWorkletNode(S.ctx, 'capture16k');
    S.node.port.onmessage = ev => onFrame(ev.data);
    const mute = S.ctx.createGain(); mute.gain.value = 0;
    S.src.connect(S.node); S.node.connect(mute); mute.connect(S.ctx.destination);
    S.stream.getAudioTracks()[0].addEventListener('ended', () => { if (S.live) toast('麦克风连接中断了', 'warn'); });
  }
}

function onFrame(d) {
  S.mic = level(d.rms);
  // Capture time of the end of this frame on the page clock. A frame reaches this thread a little after it was captured,
  // so the smallest offset seen is the true one. Sent with the frame, it lets the server place the audio where it was
  // said, however late the network delivers it (Recorder.participant).
  if (typeof d.t === 'number') {
    S.clock = true;
    const off = performance.now() / 1000 - d.t;
    if (S.base === null || off < S.base) S.base = off;
  }
  if (S.live) {
    setBars($('#liveBars'), S.mic);
    if (S.ws && S.ws.readyState === 1 && !S.ws.clock) S.ws.send(d.pcm);   // a worklet without t (older cached copy)
    else if (S.ws && S.ws.readyState === 1) {
      const b = new ArrayBuffer(8 + d.pcm.byteLength);
      new DataView(b).setFloat64(0, d.t + S.base, true);
      new Uint8Array(b, 8).set(new Uint8Array(d.pcm));
      S.ws.send(b);
    }
  } else if (!$('#s-pre').hidden) {
    setBars($('#bars'), S.mic);
    if (S.mic > 0.35 && !S.heard) { S.heard = true; $('#micMsg').textContent = '很好，能听到你的声音'; }
  }
}

function onAudio(buf) {
  if (!S.ctx || buf.byteLength < 6) return;
  const e = new DataView(buf).getUint32(0, true);
  if (e < S.epoch) return;                        // stale speech from before an interruption
  if (e > S.epoch) flush(e, true);
  const n = (buf.byteLength - 4) >> 1, pcm = new Int16Array(buf, 4, n);
  const ab = S.ctx.createBuffer(1, n, 24000), ch = ab.getChannelData(0);
  for (let i = 0; i < n; i++) ch[i] = pcm[i] / 32768;
  if (!S.eg) { S.eg = S.ctx.createGain(); S.eg.connect(S.out); }   // one gain per epoch: an interruption fades it out
  const s = S.ctx.createBufferSource(); s.buffer = ab; s.connect(S.eg);
  const now = S.ctx.currentTime;
  if (S.nextT < now + 0.03) S.nextT = now + S.delay;   // run dry (new reply, or late): start again after the jitter buffer
  s.start(S.nextT); s.t0 = S.nextT; S.nextT += ab.duration;
  S.sources.add(s); s.onended = () => S.sources.delete(s);
}

// An interrupted reply fades out over FADE_S and falls silent at the first pause between words 0.1-0.4 s after the
// interruption, never in the middle of a syllable. Same rule as the server uses for the recording (recorder.py fade_end).
const FADE_S = 0.2, FADE_MIN_S = 0.1, FADE_MAX_S = 0.4, FADE_WIN_S = 0.02;
function fadeEnd(x, sr, i0) {
  const w = Math.round(FADE_WIN_S * sr), a = i0 + Math.round(FADE_MIN_S * sr), b = Math.min(x.length, i0 + Math.round(FADE_MAX_S * sr));
  if (b - a < w) return Math.min(x.length, Math.max(i0, b));
  const rms = (s) => { let q = 0; for (let i = s; i < s + w; i++) q += x[i] * x[i]; return Math.sqrt(q / w); };
  const lo = Math.max(0, i0 - Math.round(0.5 * sr)), n = Math.floor((b - lo) / w), lv = [];
  for (let k = 0; k < n; k++) lv.push(rms(lo + k * w));
  lv.sort((p, q) => p - q);
  const speech = lv.length ? lv[Math.min(lv.length - 1, Math.floor(0.9 * (lv.length - 1) + 0.5))] : 0;
  let best = a + (w >> 1), bestE = Infinity;
  for (let s = a; s + w <= b; s += w) {
    const e = rms(s);
    if (e < 0.1 * speech) return s + (w >> 1);
    if (e < bestE) { best = s + (w >> 1); bestE = e; }
  }
  return best;
}

// soft (the server stops a reply: barge-in, safety stop): fade out to a pause between words; otherwise stop at once
function flush(e, soft) {
  S.epoch = Math.max(S.epoch, e || 0);
  const g = S.eg, srcs = Array.from(S.sources); S.sources.clear(); S.nextT = 0; S.eg = null;
  if (!S.ctx || !g) return;
  const now = S.ctx.currentTime; let end = now;
  const last = srcs.reduce((m, s) => Math.max(m, s.t0 + s.buffer.duration), 0);
  if (soft && last > now + 0.01) {
    const sr = 24000, t0 = now - 0.5, n = Math.max(0, Math.round((Math.min(last, now + FADE_MAX_S + 0.05) - t0) * sr)), x = new Float32Array(n);
    srcs.forEach(s => {
      const d = s.buffer.getChannelData(0), off = Math.round((s.t0 - t0) * sr);
      for (let i = Math.max(0, -off); i < d.length && off + i < n; i++) x[off + i] = d[i];
    });
    end = t0 + fadeEnd(x, sr, Math.round(0.5 * sr)) / sr;
    g.gain.setValueAtTime(1, Math.max(now, end - FADE_S)); g.gain.linearRampToValueAtTime(0, end);
  }
  srcs.forEach(s => { try { if (s.t0 >= end) s.stop(); else s.stop(end); } catch (x) { /* already stopped */ } });
  setTimeout(() => { try { g.disconnect(); } catch (x) { /* ignore */ } }, Math.max(0, end - now) * 1000 + 200);
}

function afterPlayback(cb) {
  const t0 = performance.now();
  (function wait() {
    if (!S.ctx || S.nextT <= S.ctx.currentTime + 0.05 || performance.now() - t0 > 90000) cb();
    else setTimeout(wait, 200);
  })();
}

function stopAudio() {
  S.live = false;
  if (S.stream) { S.stream.getTracks().forEach(t => t.stop()); S.stream = null; }
  if (S.src) { try { S.src.disconnect(); } catch (x) { /* ignore */ } S.src = null; }
  if (S.node) { try { S.node.disconnect(); } catch (x) { /* ignore */ } S.node.port.onmessage = null; S.node = null; }
  if (S.wake) { S.wake.release().catch(() => {}); S.wake = null; }
}

// ---------- live view ----------
const tbuf = new Float32Array(1024);
function frame() {
  requestAnimationFrame(frame);
  if (!S.an || $('#s-live').hidden) return;
  S.an.getFloatTimeDomainData(tbuf);
  let ss = 0; for (let i = 0; i < tbuf.length; i++) ss += tbuf[i] * tbuf[i];
  S.lvS = S.lvS * 0.75 + level(Math.sqrt(ss / tbuf.length)) * 0.25;
  S.micS = S.micS * 0.75 + (S.live ? S.mic : 0) * 0.25;
  const orb = $('#orb');
  orb.style.setProperty('--lv', S.lvS.toFixed(3));
  orb.style.setProperty('--mic', S.micS.toFixed(3));
  const now = performance.now(), sp = S.nextT > S.ctx.currentTime + 0.02;
  if (sp) S.lastSp = now;
  const want = (sp || now - S.lastSp < 600) ? 'speaking' : 'listening';
  if (want !== S.st) {
    S.st = want;
    orb.classList.toggle('listening', want === 'listening');
    $('#stTitle').textContent = want === 'speaking' ? '访谈员正在说话' : '我在听';
    $('#stSub').textContent = want === 'speaking' ? '你可以随时打断' : '慢慢说，说完稍作停顿就好';
  }
}

function renderTicks() {
  const t = $('#ticks');
  if (t.children.length !== S.total) t.innerHTML = '<li></li>'.repeat(S.total);
  Array.from(t.children).forEach((li, i) => { li.className = i + 1 < S.item ? 'past' : (i + 1 === S.item ? 'cur' : ''); });
  $('#progLabel').textContent = S.item + ' / ' + S.total;
}

async function keepAwake() {
  try { if ('wakeLock' in navigator && !S.wake) S.wake = await navigator.wakeLock.request('screen'); } catch (e) { S.wake = null; }
}

// ---------- session ----------
function connect() {
  S.ended = null; S.exiting = false; S.epoch = 0; S.nextT = 0;
  show('s-connecting');
  const ws = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws/interview');
  ws.binaryType = 'arraybuffer'; S.ws = ws;
  ws.onopen = () => {                                                  // frames carry their capture time (onFrame)
    ws.clock = !!S.clock && S.base !== null;
    if (ws.clock) ws.send(JSON.stringify({ t: 'mic', v: 2 }));
  };
  ws.onmessage = ev => { if (typeof ev.data === 'string') onMsg(JSON.parse(ev.data)); else onAudio(ev.data); };
  ws.onclose = () => {
    S.live = false;
    if (!S.ended) finish(S.exiting ? 'exit' : 'error');
    else if (S.ended === 'safety') afterPlayback(stopAudio);
  };
}

function onMsg(m) {
  if (m.t === 'ready') { if (m.delay) S.delay = m.delay; S.live = true; S.item = m.item; S.total = m.total; renderTicks(); show('s-live'); keepAwake(); }
  else if (m.t === 'progress') { S.item = m.item; S.total = m.total; renderTicks(); }
  else if (m.t === 'flush') flush(m.e, true);
  else if (m.t === 'busy') finish('busy');
  else if (m.t === 'duplicate') finish('dup');
  else if (m.t === 'end') finish(m.reason);
}

function finish(reason) {
  if (S.ended) return;                 // the first end wins; the safety page stays while its spoken message plays
  S.ended = reason; S.live = false; clearTimeout(S.exitTimer);
  if (reason === 'safety') { showSupport('s-support', '#hotlines'); return; }
  if (reason === 'completed') { afterPlayback(() => { stopAudio(); show('s-completed'); }); return; }
  flush(S.epoch); stopAudio();
  if (S.ws && S.ws.readyState <= 1) { try { S.ws.close(); } catch (e) { /* ignore */ } }
  if (reason === 'exit') show('s-exit');
  else if (reason === 'busy') enterQueue(true);       // the slot is taken: wait in line
  else if (reason === 'dup') show('s-dup');
  else if (reason === 'closed' || reason === 'contact') init();     // contact: none saved (main.py set_contact)
  else show('s-error');
}

async function leave() {
  const ok = await ask('结束这次访谈？', '到目前为止的内容和进度都会保存，下次登录可以从这里继续。', '结束并保存', 'danger', '继续访谈');
  if (!ok || S.ended || !S.live) return;
  S.exiting = true; S.live = false; flush(S.epoch);
  try { S.ws.send(JSON.stringify({ t: 'end' })); } catch (e) { /* closing anyway */ }
  show('s-saving');
  S.exitTimer = setTimeout(() => finish('exit'), 30000);
}

async function showSupport(id, sel) {
  show(id);
  let hs = [];
  try { hs = (await api('/api/support')).hotlines || []; } catch (e) { hs = []; }
  $(sel).innerHTML = hs.map(h => {
    const tel = String(h.number || '').split(/[\/、,，]/)[0].replace(/[^\d+-]/g, '');
    return '<a class="hot" href="tel:' + esc(tel) + '"><div><div class="nm">' + esc(h.name) + '</div><div class="nt">' + esc(h.note || '') +
      '</div></div><div class="no">' + esc(h.number) + '</div></a>';
  }).join('');
}

// ---------- before the interview ----------
const EMAIL_RE = /^[^@ ]+@[^@ ]+[.][^@ .]+$/;          // as EMAIL_RE in main.py (which checks again)
function contactOk() { return EMAIL_RE.test($('#ecEmail').value.trim()) && !!$('#ecName').value.trim() && $('#ecConsent').checked; }
function updStart() {
  const c = $('#consent').checked, k = contactOk(), m = !!S.stream;
  $('#btnStart').disabled = !(c && k && m && S.ready);
  $('#startHint').textContent = !c ? '请先勾选录音同意' : (!k ? '请填写紧急联系人并勾选同意' : (!m ? '请先开启麦克风' : (!S.ready ? '系统准备中，请稍候…' : '')));
}

async function refreshState() {
  clearTimeout(S.stTimer);
  let st;
  try { st = await api('/api/interview/state'); } catch (e) { S.stTimer = setTimeout(refreshState, 8000); return; }
  if ($('#s-pre').hidden) return;
  S.ready = st.engine_ready;
  const nt = $('#pfNotice');
  if (!st.engine_ready) { nt.textContent = '系统正在准备中，大约需要一两分钟，请稍候…'; nt.hidden = false; }
  else if (st.busy) {
    nt.textContent = '目前有一场访谈正在进行' + (st.waiting ? '，另有 ' + st.waiting + ' 人在等候' : '') + '。点击开始后，你会进入等候队列，轮到你时页面会提醒你。';
    nt.hidden = false;
  } else nt.hidden = true;
  updStart();
  S.stTimer = setTimeout(refreshState, st.engine_ready ? 15000 : 8000);
}

async function init() {
  let st;
  try { st = await api('/api/interview/state'); }
  catch (e) { $('#errLead').textContent = '暂时无法连接到服务器，请稍后刷新页面重试。'; show('s-error'); return; }
  S.total = st.total;
  if (st.status === 'completed') { show('s-completed'); return; }
  if (st.status === 'stopped_safety') { showSupport('s-paused', '#hotlines2'); return; }
  if (st.queue && st.queue.kind === 'wait') { enterQueue(false); return; }     // reloaded while waiting: back to the waiting page
  $('#pfEyebrow').textContent = st.resume ? '欢迎回来' : '开始之前';
  $('#pfTitle').textContent = st.resume ? '我们从上次停下的地方继续' : '开始之前，确认几件小事';
  $('#pfLead').textContent = st.resume
    ? '上次的访谈进行到第 ' + st.item + ' 部分（共 ' + st.total + ' 部分），之前聊过的内容都已保存，不需要重复。'
    : '这是一次关于你性别认同经历的语音访谈，整个过程像聊天一样进行，你只需要按照自己的节奏讲述。';
  $('#btnStart').textContent = st.resume ? '继续访谈' : '开始访谈';
  const ec = st.contact || {};                     // the emergency contact, pre-filled; agreed to again each time
  $('#ecEmail').value = ec.email || ''; $('#ecName').value = ec.name || ''; $('#ecConsent').checked = false;
  show('s-pre');
  await refreshState();
}

// ---------- waiting line (one interview at a time; see app/server/waitlist.py) ----------
const Q = { ws: null, want: false, state: '', holdEnd: 0, timer: 0, flash: 0, retry: 0, actx: null, title: document.title };
const wsBase = () => (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host;

function enterQueue(join) {
  stopAudio();                                     // the microphone stays off while waiting; it opens again at the start
  Q.state = '';
  $('#qAhead').textContent = '–'; $('#qEtaPre').textContent = ''; $('#qEtaNum').textContent = '–'; $('#qEtaUnit').textContent = '';
  $('#qAheadSub').textContent = '正在获取排队信息…'; $('#qEtaSub').textContent = ''; $('#qStamp').textContent = '';
  renderLane(0); updNotifyBtn(); show('s-queue'); openQueue(join);
}

function openQueue(join) {
  Q.want = true;
  const ws = new WebSocket(wsBase() + '/ws/queue?join=' + (join ? 1 : 0)); Q.ws = ws;
  ws.onopen = () => { if (Q.ws === ws) { Q.retry = 0; setQLive(true); } };
  ws.onmessage = ev => { if (Q.ws === ws) onQueueMsg(JSON.parse(ev.data)); };
  ws.onclose = () => {
    if (Q.ws !== ws) return;
    Q.ws = null; setQLive(false);
    if (Q.want) { Q.retry = Math.min(Q.retry + 1, 5); setTimeout(() => { if (Q.want && !Q.ws) openQueue(false); }, 1000 * Q.retry); }
  };
}

function closeQueue() {
  Q.want = false; Q.state = ''; clearTimeout(Q.timer); stopFlash();
  const ws = Q.ws; Q.ws = null;
  if (ws) { try { ws.close(); } catch (e) { /* ignore */ } }
}

function onQueueMsg(m) {
  if (m.t === 'queue') { if (Q.state !== 'wait') { Q.state = 'wait'; stopFlash(); show('s-queue'); } renderQueue(m); }
  else if (m.t === 'call') yourTurn(m.hold_s);
  else if (m.t === 'missed') { closeQueue(); showGone('missed'); }
  else if (m.t === 'none') { closeQueue(); if (m.why === 'away') showGone('away'); else init(); }
  else if (m.t === 'started' || m.t === 'duplicate') { closeQueue(); show('s-dup'); }     // the interview runs in another tab
  else if (m.t === 'closed') { closeQueue(); init(); }
}

function setQLive(on) {
  $('#qLive').classList.toggle('off', !on);
  $('#qLiveTxt').textContent = on ? '实时更新中' : '连接中断，正在重新连接…';
}

function renderLane(ahead) {
  const MAXD = 5;
  let h = '<li class="busy"><i></i><span>进行中</span></li>';
  for (let i = 0; i < Math.min(ahead, MAXD); i++) h += '<li><i></i><span></span></li>';
  if (ahead > MAXD) h += '<li class="more"><i></i><span>+' + (ahead - MAXD) + '</span></li>';
  $('#qLane').innerHTML = h + '<li class="me"><i></i><span>你</span></li>';
}

function renderQueue(m) {
  $('#qAhead').textContent = m.ahead;
  $('#qAheadSub').textContent = m.ahead === 0 ? '你是下一位' : '前面的人结束后，会依次轮到你';
  const s = m.eta_s; let pre = '约', n, unit = '分钟';
  if (s <= 60) { pre = ''; n = 1; unit = '分钟内'; }
  else if (s < 600) n = Math.ceil(s / 60);
  else if (s < 5400) n = Math.round(s / 300) * 5;
  else { n = Math.round(s / 1800) / 2; unit = '小时'; }      // long waits in half hours
  $('#qEtaPre').textContent = pre; $('#qEtaNum').textContent = n; $('#qEtaUnit').textContent = unit;
  $('#qEtaSub').textContent = '大致估计，会随访谈进度自动更新';
  renderLane(m.ahead);
  const d = new Date();
  $('#qStamp').textContent = '最近更新 ' + pad(d.getHours()) + ':' + pad(d.getMinutes()) + ':' + pad(d.getSeconds());
}

function yourTurn(hold) {
  Q.holdEnd = Date.now() + hold * 1000;
  if (Q.state !== 'call') {
    Q.state = 'call'; $('#btnTurnStart').disabled = false; show('s-turn');
    chime(); notifyTurn(); startFlash();
  }
  tickTurn();
}

function tickTurn() {
  clearTimeout(Q.timer);
  const left = Math.max(0, Math.ceil((Q.holdEnd - Date.now()) / 1000));
  $('#turnLeft').textContent = Math.floor(left / 60) + ':' + pad(left % 60);
  if (Q.state === 'call' && left > 0) Q.timer = setTimeout(tickTurn, 500);
}

function showGone(why) {
  const away = why === 'away';
  $('#goneEyebrow').textContent = away ? '排队位置已失效' : '名额已让出';
  $('#goneTitle').textContent = away ? '需要重新排队' : '这次没有赶上';
  $('#goneLead').textContent = away
    ? '等候页面关闭超过十分钟，排队位置已经失效。你可以重新排队，到目前为止的访谈进度不受影响。'
    : '轮到你之后两分钟内没有开始，名额已经让给了下一位参与者。你可以重新排队，到目前为止的访谈进度不受影响。';
  show('s-missed');
}

async function leaveQueue() {
  const ok = await ask('退出排队？', '退出后不会保留你的排队位置。之后可以随时重新开始，到目前为止的访谈进度不受影响。', '退出排队', 'danger', '继续等候');
  if (!ok || !Q.want) return;
  closeQueue();
  try { await api('/api/queue/leave', { body: {} }); } catch (e) { /* the place lapses on its own */ }
  init();
}

// the turn alert: a soft two-note chime, a blinking tab title, and a system notification if the participant allowed it
function chime() {
  try {
    let c = S.ctx;
    if (!c) { if (!Q.actx) { const AC = window.AudioContext || window.webkitAudioContext; Q.actx = new AC(); } c = Q.actx; }
    if (c.state !== 'running') c.resume().catch(() => {});
    const t0 = c.currentTime + 0.05;
    [[659.25, 0], [880, 0.2], [659.25, 1.0], [880, 1.2]].forEach(([f, d]) => {
      const o = c.createOscillator(), g = c.createGain();
      o.type = 'sine'; o.frequency.value = f;
      g.gain.setValueAtTime(0.0001, t0 + d);
      g.gain.exponentialRampToValueAtTime(0.22, t0 + d + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, t0 + d + 0.9);
      o.connect(g); g.connect(c.destination); o.start(t0 + d); o.stop(t0 + d + 0.95);
    });
  } catch (e) { /* no sound: the page and the tab title still change */ }
}
function unlockChime() {      // after a reload the browser only allows sound once the page has been touched
  if (!Q.want || S.ctx) return;
  try {
    if (!Q.actx) { const AC = window.AudioContext || window.webkitAudioContext; Q.actx = new AC(); }
    if (Q.actx.state !== 'running') Q.actx.resume().catch(() => {});
  } catch (e) { /* ignore */ }
}
function startFlash() {
  stopFlash(); let on = true;
  document.title = '【轮到你了】' + Q.title;
  Q.flash = setInterval(() => { on = !on || !document.hidden; document.title = on ? '【轮到你了】' + Q.title : Q.title; }, 1000);
}
function stopFlash() { clearInterval(Q.flash); Q.flash = 0; document.title = Q.title; }
function updNotifyBtn() {
  $('#btnNotify').hidden = !('Notification' in window) || !window.isSecureContext || Notification.permission !== 'default';
}
function notifyTurn() {
  if (!('Notification' in window) || Notification.permission !== 'granted' || !document.hidden) return;
  try {
    const n = new Notification('轮到你了', { body: '访谈员已经准备好了。请回到访谈页面，在两分钟内点击“开始访谈”。', tag: 'fd-turn', requireInteraction: true });
    n.onclick = () => { window.focus(); n.close(); };
  } catch (e) { /* some mobile browsers only notify through a service worker */ }
}

initBars($('#bars')); initBars($('#liveBars'));
$('#consent').addEventListener('change', updStart);
['#ecEmail', '#ecName'].forEach(s => $(s).addEventListener('input', () => { $('#ecErr').textContent = ''; updStart(); }));
$('#ecConsent').addEventListener('change', updStart);
$('#btnMic').addEventListener('click', async () => {
  const b = $('#btnMic'); b.disabled = true; $('#micMsg').textContent = '';
  try {
    await ensureAudio();
    b.textContent = '麦克风已开启'; $('#bars').classList.add('on');
    if (!S.heard) $('#micMsg').textContent = '对着麦克风说句话试试';
  } catch (e) { b.disabled = false; $('#micMsg').textContent = e.message; $('#micMsg').style.color = 'var(--warn)'; }
  updStart();
});
$('#btnStart').addEventListener('click', async () => {
  $('#btnStart').disabled = true; $('#ecErr').textContent = '';
  try { await api('/api/contact', { body: { email: $('#ecEmail').value.trim(), name: $('#ecName').value.trim(), consent: $('#ecConsent').checked } }); }
  catch (e) { $('#ecErr').textContent = e.message; updStart(); return; }
  try { await ensureAudio(); connect(); }
  catch (e) { toast(e.message, 'warn'); updStart(); }
});
$('#btnEnd').addEventListener('click', leave);
$('#btnLeaveQ').addEventListener('click', leaveQueue);
$('#btnTurnLeave').addEventListener('click', leaveQueue);
$('#btnRequeue').addEventListener('click', () => enterQueue(true));
$('#btnTurnStart').addEventListener('click', async () => {
  const b = $('#btnTurnStart'); b.disabled = true;
  try { await ensureAudio(); } catch (e) { toast(e.message, 'warn'); b.disabled = false; return; }
  closeQueue(); connect();
});
$('#btnNotify').addEventListener('click', async () => {
  let p = 'default';
  try { p = await Notification.requestPermission(); } catch (e) { /* ignore */ }
  toast(p === 'granted' ? '已开启：轮到你时浏览器会通知你' : '浏览器没有允许通知，轮到你时页面仍会响起提示音');
  updNotifyBtn();
});
document.addEventListener('pointerdown', unlockChime);
document.addEventListener('keydown', unlockChime);
document.querySelectorAll('.js-logout').forEach(b => b.addEventListener('click', logout));
document.querySelectorAll('.js-reload').forEach(b => b.addEventListener('click', () => location.reload()));
window.addEventListener('beforeunload', e => { if (S.live) { e.preventDefault(); e.returnValue = ''; } });
document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible' && S.live) { S.wake = null; keepAwake(); } });
requestAnimationFrame(frame);
init();
