// Admin console: overview, participants, interview detail (audio + transcript), risk incidents, settings.
'use strict';
const qa = (s, el) => Array.from((el || document).querySelectorAll(s));
const STATUS = { not_started: ['未开始', ''], in_progress: ['进行中', 'accent'], completed: ['已完成', 'ok'], stopped_safety: ['安全终止', 'warn'] };
const LEVEL = { high: ['高风险', 'warn'], moderate: ['需关注', 'amber'], none: ['无', ''] };
const CAT = { suicide: '自杀相关', self_harm: '自伤', harm_others: '伤害他人', abuse: '遭受暴力或虐待', acute_crisis: '急性危机', distress: '明显痛苦', none: '—' };
const END = { completed: '访谈完成', participant_exit: '参与者结束', disconnected: '连接断开', safety_stop: '安全终止', server_error: '服务器错误', silence_pause: '长时间无回应，已暂停' };
const ACTION = { interview_stopped: '已终止访谈', flagged_continue: '标记后继续' };
const view = $('#view');

const chip = (map, k) => { const v = map[k] || [k || '—', '']; return '<span class="chip ' + v[1] + '">' + esc(v[0]) + '</span>'; };
function prog(k, st, n) {                       // n: number of outline items (from the server)
  const d = st === 'completed' ? n : Math.min(n, Math.max(0, (k || 1) - 1));
  let s = '<span class="prog">';
  for (let i = 0; i < n; i++) s += '<i class="' + (i < d ? 'd' : '') + '"></i>';
  return s + '</span><span class="num small">' + d + '/' + n + '</span>';
}
function head(eyebrow, title, sub, tools) {
  return '<div class="head reveal"><div><div class="eyebrow">' + eyebrow + '</div><h1>' + title + '</h1>' +
    (sub ? '<p class="sub">' + sub + '</p>' : '') + '</div><div class="toolbar">' + (tools || '') + '</div></div>';
}
function setBadge(n) { const b = $('#badge'); b.textContent = n; b.hidden = !n; }
async function refreshBadge() {
  try { const xs = await api('/api/admin/incidents'); setBadge(xs.filter(x => !x.reviewed_at).length); } catch (e) { /* ignore */ }
}

const routes = {};
async function route() {
  const parts = (location.hash.slice(1) || 'overview').split('/');
  const v = routes[parts[0]] ? parts[0] : 'overview';
  qa('#nav a').forEach(a => a.classList.toggle('on', a.dataset.v === (v === 'interview' ? 'participants' : v)));
  view.innerHTML = '<div class="empty">加载中…</div>';
  try { await routes[v](parts[1]); }
  catch (e) { view.innerHTML = '<div class="empty">加载失败：' + esc(e.message) + '</div>'; }
}
window.addEventListener('hashchange', route);

// ---------- overview ----------
routes.overview = async function () {
  const o = await api('/api/admin/overview');
  $('#me').textContent = o.me; setBadge(o.unreviewed);
  const c = o.counts;
  const stat = (k, v, extra, cls) => '<div class="stat"><div class="k">' + k + '</div><div class="v ' + (cls || '') + '">' + v + (extra ? '<small>' + extra + '</small>' : '') + '</div></div>';
  const line = (on, txt) => '<p><span class="dot ' + (on ? 'on' : 'off') + '"></span>' + txt + '</p>';
  view.innerHTML = head('Overview', '概览', '更新于 ' + fmtTime(Date.now() / 1000),
      '<button class="btn sm" id="rf">刷新</button><a class="btn sm primary" href="/api/admin/export?ids=all">导出全部数据</a>') +
    '<div class="stats reveal">' + stat('参与者', o.participants) + stat('进行中', c.in_progress, '其中 ' + o.active + ' 位正在访谈') +
      stat('已完成', c.completed) + stat('安全终止', c.stopped_safety) + stat('待复核风险事件', o.unreviewed, '', o.unreviewed ? 'alert' : '') + '</div>' +
    '<div class="grid2 reveal"><div class="card"><h3 style="margin-bottom:16px">系统状态</h3>' +
      line(o.engine, '语音模型 Sophon：' + (o.engine ? '运行中' : '未连接')) +
      line(o.asr, '语音识别 ASR：' + (o.asr ? '已加载' : '加载中或不可用')) +
      line(o.active < o.capacity, '同时访谈：' + o.active + ' / ' + o.capacity) +
      line(!o.waiting, '排队等候：' + (o.waiting ? o.waiting + ' 人' : '无')) +
      line(o.backup.ok, '数据备份：' + (o.backup.ok ? '数据库 ' + fmtTime(o.backup.hourly_at) + ' · 完整 ' + fmtTime(o.backup.nightly_at)
        : esc(o.backup.problems.join('；')))) + '</div>' +
    '<div class="card"><h3 style="margin-bottom:16px">常用操作</h3><p><a href="#participants">新建参与者账号</a></p>' +
      '<p><a href="#incidents">查看风险事件</a></p><p style="margin:0"><a href="#settings">提醒邮件与支持热线</a></p></div></div>';
  $('#rf').onclick = route;
};

// ---------- participants ----------
const KIND = { manual: '测试账号', auto: '自动测试' };      // users.test_kind; alert e-mails: mailer.py
const kindChip = k => (k ? ' <span class="chip">' + KIND[k] + '</span>' : '');
const kindSelect = (id, v) => '<label class="field"><span>账号类型</span><select id="' + id + '">' +
  [['', '正式参与者'], ['manual', '测试账号（提醒邮件标题带【测试】）'], ['auto', '自动测试（不发提醒邮件）']]
    .map(([k, t]) => '<option value="' + k + '"' + ((v || '') === k ? ' selected' : '') + '>' + t + '</option>').join('') + '</select></label>';
routes.participants = async function () {
  const ps = await api('/api/admin/participants');
  const rows = ps.map(p => '<tr class="row" data-iv="' + p.interview_id + '">' +
    '<td class="nogo"><label class="check"><input type="checkbox" class="sel" value="' + p.interview_id + '"></label></td>' +
    '<td class="code">' + esc(p.code || '—') + '</td><td>' + esc(p.username) + kindChip(p.test_kind) + (p.active ? '' : ' <span class="chip">已停用</span>') + '</td>' +
    '<td>' + chip(STATUS, p.status || 'not_started') + '</td><td style="white-space:nowrap">' + prog(p.current_item, p.status, p.n_items) + '</td>' +
    '<td class="num">' + p.n_sessions + '</td><td class="num">' + fmtDur(p.total_s) + '</td>' +
    '<td>' + (p.n_incidents ? '<span class="chip ' + (p.n_unreviewed ? 'warn' : '') + '">' + p.n_incidents + (p.n_unreviewed ? ' · 待复核' : '') + '</span>' : '<span class="muted">—</span>') + '</td>' +
    '<td class="small muted" style="white-space:nowrap">' + fmtTime(p.last_login) + '</td></tr>').join('');
  view.innerHTML = head('Participants', '参与者', '共 ' + ps.length + ' 位 · 点击一行查看访谈记录与录音',
      '<button class="btn sm" id="exSel" disabled>导出所选</button><a class="btn sm" href="/api/admin/export?ids=all">导出全部</a>' +
      '<button class="btn sm primary" id="add">新建参与者</button>') +
    (ps.length
      ? '<div class="tablewrap reveal"><table class="t"><thead><tr><th style="width:44px"><label class="check"><input type="checkbox" id="all"></label></th>' +
        '<th>编号</th><th>账号</th><th>状态</th><th>进度</th><th>次数</th><th>时长</th><th>风险事件</th><th>最近登录</th></tr></thead><tbody>' + rows + '</tbody></table></div>'
      : '<div class="card empty reveal">还没有参与者。点击右上角的「新建参与者」创建账号。</div>');
  const picked = () => qa('.sel:checked').map(x => x.value);
  const upd = () => { $('#exSel').disabled = !picked().length; };
  qa('tr.row').forEach(r => r.addEventListener('click', e => { if (!e.target.closest('.nogo')) location.hash = 'interview/' + r.dataset.iv; }));
  qa('.sel').forEach(x => x.addEventListener('change', upd));
  if ($('#all')) $('#all').addEventListener('change', e => { qa('.sel').forEach(x => { x.checked = e.target.checked; }); upd(); });
  $('#exSel').onclick = () => { location.href = '/api/admin/export?ids=' + picked().join(','); };
  $('#add').onclick = createDialog;
};

function createDialog() {
  const m = modal('<h2>新建参与者</h2><p class="muted small">系统会生成登录账号和随机初始密码。密码只显示一次，请妥善转交给参与者。</p>' +
    '<div class="grid2" style="gap:0 12px;margin-top:20px"><label class="field"><span>数量</span><input type="number" id="nCount" min="1" max="200" value="1"></label>' +
    '<label class="field"><span>编号前缀</span><input type="text" id="nPrefix" value="P" maxlength="10"></label></div>' +
    kindSelect('nKind', '') +
    '<div id="single"><div class="grid2" style="gap:0 12px"><label class="field"><span>编号（可选）</span><input type="text" id="nCode" placeholder="自动生成"></label>' +
    '<label class="field"><span>登录账号（可选）</span><input type="text" id="nUser" placeholder="默认与编号相同"></label></div>' +
    '<div class="grid2" style="gap:0 12px"><label class="field"><span>年龄（可选）</span><input type="number" id="nAge" min="0" max="120"></label>' +
    '<label class="field"><span>备注（可选）</span><input type="text" id="nNotes"></label></div></div>' +
    '<p class="err" id="nErr"></p><div class="actions"><button class="btn" id="nX">取消</button><button class="btn primary" id="nGo">创建</button></div>');
  const v = id => $(id, m).value.trim();
  $('#nCount', m).oninput = () => { $('#single', m).hidden = +v('#nCount') !== 1; };
  $('#nX', m).onclick = m.close;
  $('#nGo', m).onclick = async () => {
    const b = { count: +v('#nCount') || 1, prefix: v('#nPrefix') || 'P', test_kind: v('#nKind') || null };
    if (b.count === 1) {
      if (v('#nCode')) b.code = v('#nCode');
      if (v('#nUser')) b.username = v('#nUser');
      if (v('#nAge')) b.age = +v('#nAge');
      if (v('#nNotes')) b.notes = v('#nNotes');
    }
    $('#nGo', m).disabled = true;
    try { const r = await api('/api/admin/participants', { body: b }); m.close(); showCreds(r.created, '账号已创建'); route(); }
    catch (e) { $('#nErr', m).textContent = e.message; $('#nGo', m).disabled = false; }
  };
}

function showCreds(list, title) {
  const txt = '编号\t账号\t密码\n' + list.map(x => (x.code || '') + '\t' + x.username + '\t' + x.password).join('\n');
  const m = modal('<h2>' + esc(title) + '</h2><p class="muted small">这是唯一一次显示密码。请先复制保存，再关闭此窗口。</p>' +
    '<div class="creds">' + esc(txt) + '</div><div class="actions"><button class="btn" id="cCp">复制</button><button class="btn primary" id="cOk">我已保存</button></div>', 'wide', true);
  $('#cCp', m).onclick = () => copyText(txt);
  $('#cOk', m).onclick = m.close;
}

// ---------- one interview ----------
const mailState = (x, sent, err) => sent ? '已发送' : x.test_kind === 'auto' ? '不发送（自动测试账号）' : err ? '发送失败（' + esc(err) + '）' : '未发送';
function incidentCard(x) {
  return '<div class="inc ' + (x.level === 'moderate' ? 'moderate' : '') + '"><div class="inline">' + chip(LEVEL, x.level) +
    '<strong>' + esc(CAT[x.category] || x.category) + '</strong><span class="small muted">' + fmtTime(x.created_at) +
    (x.t_offset != null ? ' · 录音 ' + fmtDur(x.t_offset) : '') + ' · ' + esc(ACTION[x.action] || x.action) + '</span></div>' +
    '<div class="quote">「' + esc(x.trigger_text) + '」</div><div class="small">' + esc(x.reason) + '</div>' +
    '<div class="small muted" style="margin-top:8px">提醒邮件：研究团队 ' + mailState(x, x.emailed, x.email_error) +
    (x.level === 'high' ? ' · 紧急联系人 ' + (x.contact_to ? mailState(x, x.contact_emailed, x.contact_email_error) + '（' + esc(x.contact_to) + '）'
      : (x.test_kind === 'auto' ? '不发送（自动测试账号）' : '未填写')) : '') + ' · ' +
    (x.reviewed_at ? '已由 ' + esc(x.reviewed_by) + ' 于 ' + fmtTime(x.reviewed_at) + ' 复核' + (x.review_notes ? '：' + esc(x.review_notes) : '')
      : '<a href="javascript:void 0" class="rv" data-id="' + x.id + '">标记为已复核</a>') + '</div></div>';
}

function reviewDialog(id) {
  const m = modal('<h2>复核风险事件</h2><label class="field" style="margin-top:16px"><span>复核记录（例如：已联系参与者、评估结果、后续安排）</span>' +
    '<textarea id="rvN"></textarea></label><div class="actions"><button class="btn" id="rvX">取消</button><button class="btn primary" id="rvGo">标记为已复核</button></div>');
  $('#rvX', m).onclick = m.close;
  $('#rvGo', m).onclick = async () => {
    try { await api('/api/admin/incidents/' + id + '/review', { body: { notes: $('#rvN', m).value.trim() } }); m.close(); toast('已复核'); route(); refreshBadge(); }
    catch (e) { toast(e.message, 'warn'); }
  };
}

routes.interview = async function (id) {
  const d = await api('/api/admin/interviews/' + id);
  const p = (await api('/api/admin/participants')).find(x => String(x.interview_id) === String(id)) || {};
  const topic = {}; d.outline.forEach(x => { topic[x.id] = x.topic; });
  const where = d.status === 'completed' ? '全部完成' : '当前进度：第 ' + d.current_item + ' 项 · ' + esc(topic[d.current_item] || '');
  const sessions = d.sessions.map((s, k) => {
    const turns = s.turns.map(t => '<div class="turn ' + (t.speaker === 'participant' ? 'p' : 'i') + '" data-t="' + t.t_start + '">' +
      '<span class="ts">' + fmtDur(t.t_start) + '</span><span class="who">' + (t.speaker === 'participant' ? '参与者' : '访谈员') + '</span>' +
      '<span class="tx">' + esc(t.text) + (t.item ? '<span class="itm">第' + t.item + '项</span>' : '') + '</span></div>').join('');
    const audio = s.has_audio
      ? '<audio controls preload="none" src="/api/admin/audio/' + s.id + '/mix_stereo"></audio><p class="small muted" style="margin:0">立体声：左声道为参与者，右声道为访谈员。单独音轨：' +
        '<a href="/api/admin/audio/' + s.id + '/participant" target="_blank">参与者</a> · <a href="/api/admin/audio/' + s.id + '/interviewer" target="_blank">访谈员</a></p>'
      : '<p class="small muted" style="margin:0">' + (s.ended_at ? '没有录音文件' : '访谈进行中，录音会在结束后生成') + '</p>';
    const endc = s.end_reason === 'completed' ? 'ok' : (s.end_reason === 'safety_stop' ? 'warn' : '');
    return '<div class="sess"><div class="sess-h"><div><h3>第 ' + (k + 1) + ' 次</h3><div class="meta">' + fmtTime(s.started_at) + ' · 时长 ' + fmtDur(s.duration_s) +
      ' · 第 ' + s.start_item + ' 至 ' + (s.end_item == null ? '?' : s.end_item) + ' 项</div></div><span class="chip ' + endc + '">' +
      esc(s.ended_at ? (END[s.end_reason] || s.end_reason) : '进行中') + '</span></div>' + audio +
      (turns ? '<div class="transcript">' + turns + '</div>' : '<p class="small muted">没有文字记录</p>') + '</div>';
  }).join('');
  const tools = (d.status === 'stopped_safety' ? '<button class="btn sm" id="reopen">解除终止，允许继续</button>' : '') +
    '<button class="btn sm" id="edit">编辑信息</button><button class="btn sm" id="pw">重置密码</button>' +
    '<button class="btn sm" id="act">' + (p.active === 0 ? '启用账号' : '停用账号') + '</button>' +
    '<a class="btn sm primary" href="/api/admin/export?ids=' + d.id + '">导出</a>';
  view.innerHTML = '<a class="back" href="#participants">← 参与者列表</a>' +
    head('Interview · ' + esc(d.username), esc(d.code || d.username), chip(STATUS, d.status) + '&nbsp;&nbsp;' + where, tools) +
    '<div class="grid2 reveal"><div class="card"><dl class="kv"><dt>编号</dt><dd>' + esc(d.code || '—') + '</dd><dt>登录账号</dt><dd>' + esc(d.username) + '</dd>' +
      '<dt>账号类型</dt><dd>' + (KIND[d.test_kind] || '正式参与者') + '</dd>' +
      '<dt>紧急联系人</dt><dd>' + (d.ec_email ? esc(d.ec_email) + '<br><span class="small muted">对参与者的称呼：' + esc(d.ec_name || '—') +
        ' · 同意通知于 ' + fmtTime(d.ec_consent_at) + '</span>' : '未填写') + '</dd>' +
      '<dt>年龄</dt><dd>' + esc(d.age == null ? '—' : d.age) + '</dd><dt>备注</dt><dd>' + esc(d.notes || '—') + '</dd>' +
      '<dt>希望的称呼</dt><dd>' + esc(d.preferred_name || '—') + '</dd><dt>首次开始</dt><dd>' + fmtTime(d.started_at) + '</dd>' +
      '<dt>完成时间</dt><dd>' + fmtTime(d.completed_at) + '</dd></dl></div>' +
    '<div class="card"><h3 style="margin-bottom:10px">访谈要点 <span class="small muted" style="font-family:var(--sans)">模型自动整理，仅供参考</span></h3>' +
      '<p class="summary">' + esc(d.summary || '暂无') + '</p></div></div>' +
    (d.incidents.length ? '<div class="section"><h2>风险事件</h2>' + d.incidents.map(incidentCard).join('') + '</div>' : '') +
    '<div class="section"><h2>访谈记录 <span class="small muted" style="font-family:var(--sans)">文字由语音识别自动生成，可能有误差，以录音为准；点击一句话可跳到录音对应位置</span></h2>' +
      (sessions || '<div class="card empty">还没有开始访谈</div>') + '</div>';
  bindInterview(d, p);
};

function bindInterview(d, p) {
  qa('.turn').forEach(t => t.addEventListener('click', () => {
    const a = t.closest('.sess').querySelector('audio');
    if (!a) return;
    a.preload = 'auto';
    const go = () => { a.currentTime = Math.max(0, +t.dataset.t - 0.3); a.play(); };
    if (a.readyState >= 1) go(); else { a.addEventListener('loadedmetadata', go, { once: true }); a.load(); }
  }));
  qa('.rv').forEach(a => a.addEventListener('click', () => reviewDialog(a.dataset.id)));
  if ($('#reopen')) $('#reopen').onclick = async () => {
    if (!await ask('允许继续访谈？', '确认已对参与者的情况进行评估。解除后，参与者下次登录可以从中断的问题继续。', '解除终止')) return;
    await api('/api/admin/interviews/' + d.id + '/reopen', { body: {} }); toast('已解除'); route();
  };
  $('#pw').onclick = async () => {
    if (!await ask('重置密码？', '旧密码将立即失效，新密码只显示一次。', '重置')) return;
    const r = await api('/api/admin/participants/' + d.user_id + '/reset_password', { body: {} });
    showCreds([{ code: d.code, username: d.username, password: r.password }], '新密码');
  };
  $('#act').onclick = async () => {
    const on = p.active === 0;
    if (!on && !await ask('停用这个账号？', '停用后参与者无法登录，已保存的记录不受影响，之后可以重新启用。', '停用', 'danger')) return;
    await api('/api/admin/participants/' + d.user_id, { method: 'PATCH', body: { active: on ? 1 : 0 } }); toast(on ? '已启用' : '已停用'); route();
  };
  $('#edit').onclick = () => {
    const m = modal('<h2>编辑参与者信息</h2><div style="margin-top:16px"><label class="field"><span>编号</span><input type="text" id="eCode" value="' + esc(d.code || '') + '"></label>' +
      '<label class="field"><span>年龄</span><input type="number" id="eAge" value="' + esc(d.age == null ? '' : d.age) + '"></label>' +
      '<label class="field"><span>备注</span><textarea id="eNotes">' + esc(d.notes || '') + '</textarea></label>' + kindSelect('eKind', d.test_kind) + '</div>' +
      '<div class="actions"><button class="btn" id="eX">取消</button><button class="btn primary" id="eGo">保存</button></div>');
    $('#eX', m).onclick = m.close;
    $('#eGo', m).onclick = async () => {
      const age = $('#eAge', m).value.trim();
      await api('/api/admin/participants/' + d.user_id, { method: 'PATCH', body: { code: $('#eCode', m).value.trim(), age: age === '' ? null : +age, notes: $('#eNotes', m).value.trim(), test_kind: $('#eKind', m).value || null } });
      m.close(); toast('已保存'); route();
    };
  };
}

// ---------- incidents ----------
routes.incidents = async function () {
  const xs = await api('/api/admin/incidents');
  setBadge(xs.filter(x => !x.reviewed_at).length);
  view.innerHTML = head('Incidents', '风险事件', '高风险会立即终止访谈并发送提醒邮件；「需关注」只记录，访谈继续，参与者端不显示。') +
    (xs.length ? '<div class="reveal">' + xs.map(x => '<div><div class="small" style="margin:18px 0 6px"><a href="#interview/' + x.interview_id + '" class="code">' +
      esc(x.code || x.username) + '</a></div>' + incidentCard(x) + '</div>').join('') + '</div>'
      : '<div class="card empty reveal">目前没有风险事件记录。</div>');
  qa('.rv').forEach(a => a.addEventListener('click', () => reviewDialog(a.dataset.id)));
};

// ---------- settings ----------
function hlRow(h) {
  return '<div class="hl-row"><input type="text" class="hName" placeholder="名称" value="' + esc(h.name || '') + '">' +
    '<input type="text" class="hNum" placeholder="号码" value="' + esc(h.number || '') + '">' +
    '<input type="text" class="hNote" placeholder="说明（如 24小时）" value="' + esc(h.note || '') + '">' +
    '<button class="btn hDel" title="删除这一行">×</button></div>';
}

routes.settings = async function () {
  const s = await api('/api/admin/settings');
  const smtp = s.smtp || {};
  const sec = ['ssl', 'starttls', 'none'].map(v => '<option value="' + v + '"' + ((smtp.security || 'ssl') === v ? ' selected' : '') + '>' +
    ({ ssl: 'SSL/TLS', starttls: 'STARTTLS', none: '不加密' })[v] + '</option>').join('');
  const fld = (label, id, type, val, ph) => '<label class="field"><span>' + label + '</span><input type="' + type + '" id="' + id + '" value="' + esc(val == null ? '' : val) + '" placeholder="' + esc(ph || '') + '" autocomplete="off"></label>';
  view.innerHTML = head('Settings', '设置') +
    '<div class="reveal"><div class="section" style="margin-top:0"><h2>风险提醒邮件</h2><div class="card">' +
      '<label class="field"><span>研究团队收件人（每行一个邮箱，例如研究人员、医院、咨询师；收到所有参与者的提醒）</span><textarea id="rcpt">' + esc((s.alert_recipients || []).join('\n')) + '</textarea></label>' +
      '<label class="check" style="margin-bottom:20px"><input type="checkbox" id="mod"' + (s.alert_on_moderate ? ' checked' : '') + '><span>「需关注」级别也发送提醒' +
      '<br><span class="small muted">高风险事件总会发送提醒。邮件只包含参与者编号、时间、类别和处理方式，不包含访谈内容。</span></span></label>' +
      '<p class="small muted">参与者的紧急联系人：每位参与者在开始访谈前填写（必填），只会收到与这位参与者有关的高风险提醒，' +
      '内容是请对方尽快联系参与者，附心理援助热线，不包含研究主题、风险类别和访谈内容。可在参与者详情页查看。</p>' +
      '<button class="btn primary sm" id="saveAlert">保存</button></div></div>' +
    '<div class="section"><h2>发件邮箱（SMTP）</h2><div class="card"><div class="grid2" style="gap:0 16px">' +
      fld('SMTP 服务器', 'sHost', 'text', smtp.host, 'smtp.qq.com') +
      '<div class="grid2" style="gap:0 12px">' + fld('端口', 'sPort', 'number', smtp.port || 465) +
      '<label class="field"><span>加密方式</span><select id="sSec">' + sec + '</select></label></div>' +
      fld('用户名', 'sUser', 'text', smtp.username) +
      '<label class="field"><span>密码或授权码</span><input type="password" id="sPass" autocomplete="new-password" placeholder="' + (smtp.password_set ? '已设置（留空表示不修改）' : '') + '"></label>' +
      fld('发件人地址', 'sFrom', 'email', smtp.sender) + '</div>' +
      '<p class="small muted">QQ 邮箱：服务器 smtp.qq.com，端口 465，SSL/TLS；用户名和发件人地址都填完整的 QQ 邮箱地址；' +
      '密码填 QQ 邮箱设置里开启 SMTP 服务时生成的授权码（不是 QQ 密码）。</p>' +
      '<div class="inline"><button class="btn primary sm" id="saveSmtp">保存</button><span class="small muted" style="margin-left:12px">测试发送到</span>' +
      '<input type="email" id="tTo" placeholder="收件邮箱"><button class="btn sm" id="tGo">发送测试邮件</button></div></div></div>' +
    '<div class="section"><h2>支持热线</h2><div class="card"><p class="small muted">访谈因高风险终止时，这些热线会显示给参与者。请确认号码准确有效。</p>' +
      '<div id="hl">' + (s.hotlines || []).map(hlRow).join('') + '</div>' +
      '<div class="inline" style="margin-top:12px"><button class="btn sm" id="hlAdd">添加一行</button><button class="btn primary sm" id="hlSave">保存</button></div></div></div>' +
    '<div class="section"><h2>修改我的密码</h2><div class="card" style="max-width:460px">' +
      '<label class="field"><span>当前密码</span><input type="password" id="pOld" autocomplete="current-password"></label>' +
      '<label class="field"><span>新密码（至少 8 位）</span><input type="password" id="pNew" autocomplete="new-password"></label>' +
      '<label class="field"><span>再次输入新密码</span><input type="password" id="pNew2" autocomplete="new-password"></label>' +
      '<button class="btn primary sm" id="pGo">修改密码</button></div></div></div>';

  const save = async (body, msg) => { try { await api('/api/admin/settings', { method: 'PUT', body }); toast(msg || '已保存'); } catch (e) { toast(e.message, 'warn'); } };
  $('#saveAlert').onclick = () => save({ alert_recipients: $('#rcpt').value.split(/\s*[\n,;，；]\s*/).filter(Boolean), alert_on_moderate: $('#mod').checked });
  $('#saveSmtp').onclick = () => save({ smtp: { host: $('#sHost').value.trim(), port: +$('#sPort').value || 465, security: $('#sSec').value,
    username: $('#sUser').value.trim(), password: $('#sPass').value, sender: $('#sFrom').value.trim() } });
  $('#tGo').onclick = async () => {
    const to = $('#tTo').value.trim(); if (!to) { toast('请填写收件邮箱', 'warn'); return; }
    $('#tGo').disabled = true;
    try { await api('/api/admin/settings/test_email', { body: { to } }); toast('测试邮件已发送'); } catch (e) { toast(e.message, 'warn'); }
    $('#tGo').disabled = false;
  };
  const bindDel = () => qa('.hDel').forEach(b => { b.onclick = () => { b.parentNode.outerHTML = ''; }; });
  bindDel();
  $('#hlAdd').onclick = () => { $('#hl').insertAdjacentHTML('beforeend', hlRow({})); bindDel(); };
  $('#hlSave').onclick = () => save({ hotlines: qa('.hl-row').map(r => ({ name: $('.hName', r).value.trim(), number: $('.hNum', r).value.trim(), note: $('.hNote', r).value.trim() })).filter(h => h.name && h.number) });
  $('#pGo').onclick = async () => {
    if ($('#pNew').value !== $('#pNew2').value) { toast('两次输入的新密码不一致', 'warn'); return; }
    try { await api('/api/password', { body: { old: $('#pOld').value, new: $('#pNew').value } }); toast('密码已修改'); qa('#pOld, #pNew, #pNew2').forEach(i => { i.value = ''; }); }
    catch (e) { toast(e.message, 'warn'); }
  };
};

qa('.js-logout').forEach(b => b.addEventListener('click', logout));
api('/api/admin/overview').then(o => { $('#me').textContent = o.me; setBadge(o.unreviewed); }).catch(() => {});
route();
