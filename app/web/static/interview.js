// Participant page: microphone (16 kHz int16 frames) -> websocket -> interviewer speech (24 kHz) playback.
'use strict';
const S = {
  ws: null, ctx: null, stream: null, src: null, node: null, out: null, an: null,
  epoch: 0, nextT: 0, sources: new Set(), live: false, ended: null, exiting: false, exitTimer: 0,
  item: 1, total: 14, ready: false, wake: null, mic: 0, lvS: 0, micS: 0, st: '', lastSp: 0, heard: false,
};
const NB = 13;
const SHAPE = Array.from({ length: NB }, (_, i) => 0.35 + 0.65 * Math.sin(Math.PI * (i + 0.5) / NB));

function show(id) {
  document.querySelectorAll('.screen').forEach(e => { e.hidden = e.id !== id; });
  $('#topActions').hidden = id === 's-live' || id === 's-connecting' || id === 's-saving';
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
    await S.ctx.audioWorklet.addModule('/static/capture-worklet.js');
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
  if (S.live) {
    setBars($('#liveBars'), S.mic);
    if (S.ws && S.ws.readyState === 1) S.ws.send(d.pcm);
  } else if (!$('#s-pre').hidden) {
    setBars($('#bars'), S.mic);
    if (S.mic > 0.35 && !S.heard) { S.heard = true; $('#micMsg').textContent = '很好，能听到你的声音'; }
  }
}

function onAudio(buf) {
  if (!S.ctx || buf.byteLength < 6) return;
  const e = new DataView(buf).getUint32(0, true);
  if (e < S.epoch) return;                        // stale speech from before an interruption
  if (e > S.epoch) flush(e);
  const n = (buf.byteLength - 4) >> 1, pcm = new Int16Array(buf, 4, n);
  const ab = S.ctx.createBuffer(1, n, 24000), ch = ab.getChannelData(0);
  for (let i = 0; i < n; i++) ch[i] = pcm[i] / 32768;
  const s = S.ctx.createBufferSource(); s.buffer = ab; s.connect(S.out);
  const now = S.ctx.currentTime;
  if (S.nextT < now + 0.03) S.nextT = now + 0.06;
  s.start(S.nextT); S.nextT += ab.duration;
  S.sources.add(s); s.onended = () => S.sources.delete(s);
}

function flush(e) {
  S.epoch = Math.max(S.epoch, e || 0);
  S.sources.forEach(s => { try { s.stop(); } catch (x) { /* already stopped */ } });
  S.sources.clear(); S.nextT = 0;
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
  ws.onmessage = ev => { if (typeof ev.data === 'string') onMsg(JSON.parse(ev.data)); else onAudio(ev.data); };
  ws.onclose = () => {
    S.live = false;
    if (!S.ended) finish(S.exiting ? 'exit' : 'error');
    else if (S.ended === 'safety') afterPlayback(stopAudio);
  };
}

function onMsg(m) {
  if (m.t === 'ready') { S.live = true; S.item = m.item; S.total = m.total; renderTicks(); show('s-live'); keepAwake(); }
  else if (m.t === 'progress') { S.item = m.item; S.total = m.total; renderTicks(); }
  else if (m.t === 'flush') flush(m.e);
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
  else if (reason === 'busy') show('s-busy');
  else if (reason === 'dup') show('s-dup');
  else if (reason === 'closed') init();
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
function updStart() {
  const c = $('#consent').checked, m = !!S.stream;
  $('#btnStart').disabled = !(c && m && S.ready);
  $('#startHint').textContent = !c ? '请先勾选录音同意' : (!m ? '请先开启麦克风' : (!S.ready ? '系统准备中，请稍候…' : ''));
}

async function refreshState() {
  let st;
  try { st = await api('/api/interview/state'); } catch (e) { setTimeout(refreshState, 8000); return; }
  S.ready = st.engine_ready;
  const nt = $('#pfNotice');
  if (!st.engine_ready) { nt.textContent = '系统正在准备中，大约需要一两分钟，请稍候…'; nt.hidden = false; setTimeout(refreshState, 8000); }
  else if (st.busy) { nt.textContent = '目前同时进行的访谈已满，可能需要稍等几分钟。'; nt.hidden = false; }
  else nt.hidden = true;
  updStart();
}

async function init() {
  let st;
  try { st = await api('/api/interview/state'); }
  catch (e) { $('#errLead').textContent = '暂时无法连接到服务器，请稍后刷新页面重试。'; show('s-error'); return; }
  S.total = st.total;
  if (st.status === 'completed') { show('s-completed'); return; }
  if (st.status === 'stopped_safety') { showSupport('s-paused', '#hotlines2'); return; }
  $('#pfEyebrow').textContent = st.resume ? '欢迎回来' : '开始之前';
  $('#pfTitle').textContent = st.resume ? '我们从上次停下的地方继续' : '开始之前，确认几件小事';
  $('#pfLead').textContent = st.resume
    ? '上次的访谈进行到第 ' + st.item + ' 部分（共 ' + st.total + ' 部分），之前聊过的内容都已保存，不需要重复。'
    : '这是一次关于你性别认同经历的语音访谈，整个过程像聊天一样进行，你只需要按照自己的节奏讲述。';
  $('#btnStart').textContent = st.resume ? '继续访谈' : '开始访谈';
  show('s-pre');
  await refreshState();
}

initBars($('#bars')); initBars($('#liveBars'));
$('#consent').addEventListener('change', updStart);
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
  $('#btnStart').disabled = true;
  try { await ensureAudio(); connect(); }
  catch (e) { toast(e.message, 'warn'); updStart(); }
});
$('#btnEnd').addEventListener('click', leave);
document.querySelectorAll('.js-logout').forEach(b => b.addEventListener('click', logout));
document.querySelectorAll('.js-reload').forEach(b => b.addEventListener('click', () => location.reload()));
window.addEventListener('beforeunload', e => { if (S.live) { e.preventDefault(); e.returnValue = ''; } });
document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible' && S.live) { S.wake = null; keepAwake(); } });
requestAnimationFrame(frame);
init();
