/** Participant session orchestration and public interview facade. */

import {api} from '../core/api-client.mjs';
import {toast} from '../core/ui.mjs';
import {app, state} from '../state.mjs';
import {
  configureAudioCallbacks,
  configureContinuousTurn,
  finishContinuousTurn,
  redo,
  releaseMicrophone,
  requestMicrophone,
  sendPendingRecording,
  toggleContinuousPause,
  toggleRecording,
} from '../audio/controller.mjs';
import {
  configureDemoCallbacks,
  createDemoSession,
  demoAnswerFor,
  demoLiveCue,
  fillDemoAnswer,
  renderDemoInterview,
  submitDemoAnswer,
} from './demo.mjs';
import {messagesHtmlFor, progressFor} from './model.mjs';
import {completionTemplate, homeTemplate, interviewTemplate, setupTemplate} from './view.mjs';

export function home() {
  releaseMicrophone();
  state.session = null;
  state.demoCues = [];
  const saved = localStorage.getItem('activeInterviewSession');
  app.innerHTML = homeTemplate(Boolean(saved));
  document.querySelector('#startButton').onclick = setup;
  document.querySelector('#demoButton').onclick = createDemoSession;
  if (saved) document.querySelector('#continueButton').onclick = continueSession;
}

export function setup() {
  app.innerHTML = setupTemplate();
  document.querySelector('#backHome').onclick = home;
  document.querySelector('#createSession').onclick = createSession;
}

export async function createSession() {
  const participantId = document.querySelector('#participantId').value.trim();
  const consent = document.querySelector('#consent').checked;
  if (!participantId) return toast('请填写匿名参与者编号', true);
  if (!consent) return toast('请先阅读并同意隐私说明', true);
  try {
    await requestMicrophone();
    state.continuousMode = true;
    state.continuousPaused = false;
    state.session = await api('/api/sessions', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({participant_id: participantId, consent, continuous_mode: true}),
    });
    localStorage.setItem('activeInterviewSession', state.session.session_id);
    renderInterview();
  } catch (error) {
    releaseMicrophone();
    toast(error.message, true);
  }
}

export async function continueSession() {
  const id = localStorage.getItem('activeInterviewSession');
  if (!id) return setup();
  try {
    state.session = await api(`/api/sessions/${id}`);
    if (state.session.completed) {
      localStorage.removeItem('activeInterviewSession');
      return complete();
    }
    await requestMicrophone();
    state.continuousMode = true;
    state.continuousPaused = false;
    renderInterview();
  } catch {
    releaseMicrophone();
    localStorage.removeItem('activeInterviewSession');
    toast('无法恢复上次访谈，请新建访谈', true);
    setup();
  }
}

export function progress() {
  return progressFor(state.session);
}

export function messagesHtml() {
  return messagesHtmlFor(state.session, state.services);
}

export function renderInterview() {
  if (state.session.completed) return complete();
  if (state.session.is_demo) return renderDemoInterview();
  app.innerHTML = interviewTemplate(state.session, messagesHtml(), progress());
  const messages = document.querySelector('#messages');
  if (messages) messages.scrollTop = messages.scrollHeight;
  document.querySelector('#pauseContinuous').onclick = toggleContinuousPause;
  document.querySelector('#finishTurn').onclick = finishContinuousTurn;
  document.querySelector('#leaveInterview').onclick = () => {
    if (confirm('确定退出当前访谈吗？已完成的回答会保留。')) home();
  };
  configureContinuousTurn();
}

export async function submitAnswer() {
  const correctedText = document.querySelector('#transcriptText').value.trim();
  if (!correctedText) return toast('转写文本不能为空', true);
  const button = document.querySelector('#submitAnswer');
  button.disabled = true;
  try {
    state.session = await api(`/api/sessions/${state.session.session_id}/answer`, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({corrected_text: correctedText}),
    });
    renderInterview();
  } catch (error) {
    button.disabled = false;
    toast(error.message, true);
  }
}

export function complete() {
  localStorage.removeItem('activeInterviewSession');
  releaseMicrophone();
  const demo = state.session.is_demo;
  app.innerHTML = completionTemplate(state.session);
  document.querySelector('#doneHome').onclick = home;
  if (demo) document.querySelector('#againDemo').onclick = createDemoSession;
}

configureDemoCallbacks({home, renderInterview});
configureAudioCallbacks({renderInterview, redo, submitAnswer});

export {
  createDemoSession,
  demoAnswerFor,
  demoLiveCue,
  fillDemoAnswer,
  renderDemoInterview,
  sendPendingRecording,
  submitDemoAnswer,
  toggleRecording,
};
