// Small helpers shared by all pages.
'use strict';
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];

async function api(path, opt = {}) {
  const o = { method: opt.method || (opt.body !== undefined ? 'POST' : 'GET'), headers: {}, credentials: 'same-origin' };
  if (opt.body !== undefined) { o.headers['Content-Type'] = 'application/json'; o.body = JSON.stringify(opt.body); }
  const r = await fetch(path, o);
  let d = null;
  try { d = await r.json(); } catch (e) { d = null; }
  if ((r.status === 401 || r.status === 403) && !opt.noRedirect) { location.href = '/'; throw new Error('登录已过期'); }
  if (!r.ok) throw new Error((d && (d.error || d.detail)) || ('请求失败（' + r.status + '）'));
  return d;
}

// HTML-escape: ampersand, angle brackets and both quote characters become numeric entities.
function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
}
const pad = n => String(n).padStart(2, '0');
// Times are shown in Beijing time wherever the viewer is (exports and alert emails use the same zone).
const _bj = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
function fmtTime(t) {
  if (!t) return '—';
  const p = {}; _bj.formatToParts(new Date(t * 1000)).forEach(x => { p[x.type] = x.value; });
  return p.year + '-' + p.month + '-' + p.day + ' ' + p.hour + ':' + p.minute;
}
function fmtDur(s) {
  s = Math.max(0, Math.round(s || 0));
  const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = s % 60;
  return h ? `${h}:${pad(m)}:${pad(x)}` : `${m}:${pad(x)}`;
}

let _toastT;
function toast(msg, kind = '') {
  let t = $('.toast');
  if (!t) { t = document.createElement('div'); t.className = 'toast'; t.setAttribute('role', 'status'); document.body.appendChild(t); }
  t.textContent = msg; t.className = 'toast show ' + kind;
  clearTimeout(_toastT); _toastT = setTimeout(() => { t.className = 'toast ' + kind; }, 2800);
}

// modal(html, cls, sticky): returns the scrim element; call .close() to dismiss.
function modal(html, cls = '', sticky = false) {
  const s = document.createElement('div');
  s.className = 'scrim';
  s.innerHTML = '<div class="modal ' + cls + '" role="dialog" aria-modal="true">' + html + '</div>';
  document.body.appendChild(s);
  const ac = new AbortController();
  s.close = () => {
    if (s.isConnected) s.outerHTML = '';
    ac.abort();
    if (s.onclose) s.onclose();
  };
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && !sticky) s.close(); }, { signal: ac.signal });
  s.addEventListener('mousedown', e => { if (e.target === s && !sticky) s.close(); });
  const f = s.querySelector('input,textarea,select'); if (f) setTimeout(() => f.focus(), 60);
  return s;
}

// ask(title, text, okLabel, okKind, cancelLabel) -> Promise<boolean>
function ask(title, text, okLabel = '确定', okKind = 'primary', cancelLabel = '取消') {
  return new Promise(resolve => {
    let settled = false;
    const m = modal('<h2>' + esc(title) + '</h2><p class="muted">' + esc(text) + '</p>' +
      '<div class="actions"><button class="btn" data-k="0">' + esc(cancelLabel) + '</button>' +
      '<button class="btn ' + okKind + '" data-k="1">' + esc(okLabel) + '</button></div>');
    m.onclose = () => { if (!settled) resolve(false); };
    m.querySelectorAll('[data-k]').forEach(b => b.onclick = () => { settled = true; m.close(); resolve(b.dataset.k === '1'); });
  });
}

async function copyText(txt) {
  try { await navigator.clipboard.writeText(txt); }
  catch (e) { toast('复制失败，请手动选择文字复制', 'warn'); return; }
  toast('已复制');
}

async function logout() {
  try { await fetch('/api/logout', { method: 'POST' }); } catch (e) { /* ignore */ }
  location.href = '/';
}
