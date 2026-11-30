/** Researcher administration pages and API calls. */

import {api} from '../core/api-client.mjs';
import {escapeHtml, toast} from '../core/ui.mjs';
import {app} from '../state.mjs';

export function adminLogin() {
  app.innerHTML = `
    <section class="page">
      <div class="page-title">
        <h1>研究人员后台</h1>
        <p>查看本机访谈记录并导出数据</p>
      </div>
      <div class="panel" style="max-width:480px;margin:auto">
        <div class="field">
          <label>管理员PIN</label>
          <input id="adminPin" type="password" inputmode="numeric">
        </div>
        <button class="button primary" id="adminLoginButton">进入后台</button>
      </div>
    </section>`;
  document.querySelector('#adminLoginButton').onclick = () => {
    loadAdmin(document.querySelector('#adminPin').value);
  };
}

export async function loadAdmin(pin) {
  try {
    const result = await api(`/api/admin/sessions?pin=${encodeURIComponent(pin)}`);
    renderAdmin(pin, result.sessions);
  } catch (error) {
    toast(error.message, true);
  }
}

function sessionListHtml(sessions) {
  if (!sessions.length) return '<div class="empty">暂无访谈记录</div>';
  return sessions.map(session => `
    <div class="session-item" data-id="${session.session_id}">
      <strong>${escapeHtml(session.participant_id)}</strong>
      <div class="session-meta">
        <span>${escapeHtml(session.created_at)}</span>
        <span>${session.safety_paused ? '需复核' : session.completed ? '已完成' : '进行中'} · ${session.response_count}轮</span>
      </div>
    </div>`).join('');
}

export function renderAdmin(pin, sessions) {
  app.innerHTML = `
    <section class="page" style="max-width:1250px">
      <div class="page-title">
        <h1>访谈记录</h1>
        <p>数据仅保存在当前电脑</p>
      </div>
      <div class="admin-grid">
        <div class="panel">
          <div style="display:flex;justify-content:space-between;align-items:center">
            <h2>访谈列表</h2>
            <button class="link-button" id="refreshAdmin">刷新</button>
          </div>
          <div class="session-list">${sessionListHtml(sessions)}</div>
        </div>
        <div class="panel" id="sessionDetail">
          <div class="empty">选择左侧记录查看详情</div>
        </div>
      </div>
    </section>`;
  document.querySelector('#refreshAdmin').onclick = () => loadAdmin(pin);
  document.querySelectorAll('.session-item').forEach(element => {
    element.onclick = () => showSession(pin, element.dataset.id);
  });
}

function responseRowsHtml(responses, pin, sessionId) {
  return responses.map(response => `
    <tr>
      <td><strong>${escapeHtml(response.section)}</strong><br>${escapeHtml(response.question_text)}</td>
      <td>${escapeHtml(response.corrected_text)}<br><small style="color:var(--muted)">自动：${escapeHtml(response.asr_text)}</small></td>
      <td>${response.audio_file
    ? `<audio controls src="/api/admin/audio/${sessionId}/${encodeURIComponent(response.audio_file)}?pin=${encodeURIComponent(pin)}"></audio>`
    : '—'}</td>
    </tr>`).join('');
}

export async function showSession(pin, id) {
  try {
    const session = await api(`/api/admin/session/${id}?pin=${encodeURIComponent(pin)}`);
    const detail = document.querySelector('#sessionDetail');
    detail.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center">
        <div>
          <h2>${escapeHtml(session.participant_id)}</h2>
          <div style="color:var(--muted);font-size:12px">${escapeHtml(session.session_id)}</div>
        </div>
        <a class="button secondary" href="/api/admin/export/${id}.csv?pin=${encodeURIComponent(pin)}">导出CSV</a>
      </div>
      <div class="table-wrap" style="margin-top:20px">
        <table>
          <thead><tr><th>问题</th><th>人工确认文本</th><th>录音</th></tr></thead>
          <tbody>${responseRowsHtml(session.responses || [], pin, id)}</tbody>
        </table>
      </div>`;
  } catch (error) {
    toast(error.message, true);
  }
}
