/** Demo-only session behaviour and view. */

import {api} from '../core/api-client.mjs';
import {escapeHtml, toast} from '../core/ui.mjs';
import {app, state} from '../state.mjs';
import {messagesHtmlFor, progressFor} from './model.mjs';

const callbacks = {home: () => {}, renderInterview: () => {}};

export function configureDemoCallbacks(values) {
  Object.assign(callbacks, values);
}

export const DEMO_ANSWERS = {
  demo_daily_01: '我想一想，我一开始有点不知道怎么组织语言。我通常早上八点左右起床，白天上课和处理作业，晚上会散步，然后回宿舍休息。',
  demo_care_01: '上次去医院时，我最想说明最近睡眠不好，而且到了诊室以后比平时更紧张，原先准备好的内容有些说不出来。',
  demo_care_02: '最难说明的是这种紧张具体怎么影响我。我会停顿很久，反复修改前面的话，也担心医生误解我的意思。',
  demo_pressure_01: '紧张的时候，我的语速会忽快忽慢，中间停顿增多，有时讲到一半会重新开始组织句子。',
  demo_support_01: '如果医生一次只问一个问题，给我几秒钟整理，并用中性的方式确认自己听到的内容，我会更容易继续说明。',
};

export function demoAnswerFor(question) {
  if (question?.is_followup) return '我的意思是，到了需要说明重要情况的时候，我会先停下来想很久，然后反复修改刚才说过的话。';
  return DEMO_ANSWERS[question?.id] || '这里是一段用于展示流程的示例回答。研究人员以后可以把它替换成正式题库和测试材料。';
}

export async function createDemoSession() {
  try {
    state.demoCues = [];
    state.session = await api('/api/sessions', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({participant_id: `DEMO_${Date.now()}`, consent: true, demo: true}),
    });
    callbacks.renderInterview();
  } catch (error) {
    toast(error.message, true);
  }
}

function demoTemplate() {
  const session = state.session;
  const question = session.question;
  const messages = messagesHtmlFor(session, state.services);
  return `<section class="interview-layout demo-layout"><aside class="side-panel"><div class="demo-tag">老师演示模式</div><h3>流程进度</h3><div class="progress-track"><div class="progress-fill" style="width:${progressFor(session)}%"></div></div><div class="progress-copy">核心问题 ${Math.min(session.core_index + 1, session.total_core_questions)} / ${session.total_core_questions}</div><h3>本页可展示</h3><ul class="demo-checklist"><li>连续推进题库</li><li>回答中的实时回应</li><li>根据回答动态追问</li><li>非诱导问题约束</li></ul><button class="button ghost demo-exit" id="exitDemo">退出演示</button></aside><div class="chat-shell"><div class="chat-header"><strong>${escapeHtml(question?.section || 'AI访谈演示')}</strong><span>${question?.is_followup ? 'AI根据上一回答生成受控追问' : '演示题库 · Qwen动态衔接'}</span></div><div class="demo-banner">演示数据，不使用麦克风，不采集真实患者信息。点击下方按钮即可走完整个流程。</div><div class="messages" id="messages">${messages}</div><div class="composer demo-composer"><label for="demoText"><strong>模拟患者回答</strong></label><textarea id="demoText" placeholder="可自己输入，或点击“填入示例回答”"></textarea><div id="demoCueResult" class="demo-cue-result">${state.demoCues.length ? `AI实时回应：${escapeHtml(state.demoCues[state.demoCues.length - 1].text)}` : '先填入回答，再点击“演示实时回应”'}</div><div class="demo-actions"><button class="button ghost" id="fillDemo">填入示例回答</button><button class="button secondary" id="demoCue">演示实时回应</button><button class="button primary" id="submitDemo">提交回答，查看下一题</button></div></div></div></section>`;
}

export function renderDemoInterview() {
  app.innerHTML = demoTemplate();
  const messages = document.querySelector('#messages');
  if (messages) messages.scrollTop = messages.scrollHeight;
  document.querySelector('#fillDemo').onclick = fillDemoAnswer;
  document.querySelector('#demoCue').onclick = demoLiveCue;
  document.querySelector('#submitDemo').onclick = submitDemoAnswer;
  document.querySelector('#exitDemo').onclick = callbacks.home;
  const replay = document.querySelector('#replayQuestion');
  if (replay) replay.onclick = () => {
    const audio = document.querySelector('#questionAudio');
    audio.currentTime = 0;
    audio.play().catch(() => toast('请先启动本地语音服务', true));
  };
}

export function fillDemoAnswer() {
  const input = document.querySelector('#demoText');
  input.value = demoAnswerFor(state.session.question);
  input.focus();
}

export async function demoLiveCue() {
  const partialText = document.querySelector('#demoText').value.trim();
  if (!partialText) return toast('请先填入示例回答', true);
  const button = document.querySelector('#demoCue');
  button.disabled = true;
  button.textContent = 'AI正在判断…';
  try {
    const result = await api(`/api/sessions/${state.session.session_id}/demo-live-cue`, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({partial_text: partialText, prior_keys: state.demoCues.map(row => row.key)}),
    });
    const cue = result.cue || 'none';
    const text = result.text || '此处不插话，避免打断参与者';
    state.demoCues.push({key: cue, text, reason: result.reason || ''});
    document.querySelector('#demoCueResult').innerHTML = `<strong>AI实时判断：</strong>${escapeHtml(text)}<small>${escapeHtml(result.reason || '')}</small>`;
    if (cue !== 'none') new Audio(`/api/backchannel/audio?key=${encodeURIComponent(cue)}`).play().catch(() => {});
  } catch (error) {
    toast(error.message, true);
  } finally {
    button.disabled = false;
    button.textContent = '再演示一次实时回应';
  }
}

export async function submitDemoAnswer() {
  const correctedText = document.querySelector('#demoText').value.trim();
  if (!correctedText) return toast('请先填入或输入示例回答', true);
  const button = document.querySelector('#submitDemo');
  button.disabled = true;
  button.textContent = 'Qwen正在决定下一步…';
  try {
    state.session = await api(`/api/sessions/${state.session.session_id}/demo-answer`, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        corrected_text: correctedText,
        backchannels: state.demoCues.map(row => row.key).filter(key => key !== 'none'),
      }),
    });
    state.demoCues = [];
    callbacks.renderInterview();
  } catch (error) {
    button.disabled = false;
    button.textContent = '提交回答，查看下一题';
    toast(error.message, true);
  }
}
