/** Pure interview projections. */

import {escapeHtml} from '../core/ui.mjs';

export function progressFor(session) {
  if (!session?.total_core_questions) return 0;
  return Math.min(100, Math.round((session.core_index / session.total_core_questions) * 100));
}

export function messagesHtmlFor(session, services = {}) {
  const rows = [];
  for (const record of session?.responses || []) {
    rows.push(`<div class="message"><div class="avatar">AI</div><div><div class="bubble">${escapeHtml(record.question_text)}</div></div></div>`);
    rows.push(`<div class="message user"><div class="avatar">我</div><div class="bubble">${escapeHtml(record.corrected_text)}</div></div>`);
  }
  if (!session?.question) return rows.join('');
  const audio = session.is_demo && !services.tts
    ? '<div class="audio-unavailable">已显示AI问题；启动本地语音服务后可播放合成语音。</div>'
    : `<div class="audio-question"><audio id="questionAudio" controls autoplay src="/api/sessions/${session.session_id}/question/audio"></audio><button class="link-button" id="replayQuestion">重新播放</button></div>`;
  rows.push(`<div class="message"><div class="avatar">AI</div><div><div class="bubble">${escapeHtml(session.question.text)}</div>${audio}</div></div>`);
  return rows.join('');
}
