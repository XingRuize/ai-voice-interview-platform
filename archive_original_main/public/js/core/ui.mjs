/** Small presentation helpers with no interview-flow decisions. */

import {api} from './api-client.mjs';
import {serviceBadge, state, toastEl} from '../state.mjs';

export function toast(message, error = false) {
  toastEl.textContent = message;
  toastEl.className = `toast show${error ? ' error' : ''}`;
  setTimeout(() => { toastEl.className = 'toast'; }, 3500);
}

export function escapeHtml(value = '') {
  return String(value).replace(/[&<>'"]/g, character => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;',
  }[character]));
}

export async function checkHealth() {
  try {
    const result = await api('/api/health');
    state.services = result.services;
    const speech = result.services.asr && result.services.tts;
    const qwen = result.services.dialogue;
    const processor = result.services.dialogue_processor;
    serviceBadge.textContent = speech
      ? (qwen
        ? (processor === 'gpu' ? '语音与Qwen GPU正常' : processor === 'cpu' ? '语音正常 · Qwen正在使用CPU' : '语音与Qwen正常')
        : '语音正常 · Qwen兜底模式')
      : (qwen ? '文本演示可用 · 语音尚未启动' : '语音模型尚未启动');
    serviceBadge.className = `status-pill ${speech ? 'good' : qwen ? 'neutral' : 'bad'}`;
  } catch {
    serviceBadge.textContent = '无法连接本地服务';
    serviceBadge.className = 'status-pill bad';
  }
}

export function setContinuousStatus(title, hint = '', mode = 'waiting') {
  const status = document.querySelector('#continuousStatus');
  const detail = document.querySelector('#continuousHint');
  const orb = document.querySelector('#liveOrb');
  if (status) status.textContent = title;
  if (detail) detail.textContent = hint;
  if (orb) orb.className = `live-orb ${mode}`;
}
