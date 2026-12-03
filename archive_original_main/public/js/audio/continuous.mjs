/** Continuous interview recording controls and question-audio transitions. */

import {setContinuousStatus, toast} from '../core/ui.mjs';
import {state} from '../state.mjs';
import {createRecorder, ensureMicrophone} from './media.mjs';
import {startListeningMonitor, stopListeningMonitor} from './monitor.mjs';
import {uploadRecording} from './upload.mjs';

export function discardCurrentRecording() {
  if (state.mediaRecorder?.state !== 'recording') return;
  state.discardRecording = true;
  state.endingRecording = true;
  stopListeningMonitor();
  state.mediaRecorder.onstop = () => {
    state.discardRecording = false;
    state.endingRecording = false;
    if (state.continuousMode && !state.continuousPaused && !state.aiSpeaking) {
      startContinuousRecording();
    }
  };
  state.mediaRecorder.stop();
}

export function configureContinuousTurn() {
  const audio = document.querySelector('#questionAudio');
  const replay = document.querySelector('#replayQuestion');
  const fallback = document.querySelector('#startListeningFallback');
  const begin = () => {
    state.aiSpeaking = false;
    if (!state.continuousPaused) startContinuousRecording();
  };
  if (fallback) fallback.onclick = begin;
  if (!audio) {
    state.aiSpeaking = false;
    setContinuousStatus('问题已显示', '点击下方链接开始回答', 'waiting');
    if (fallback) fallback.hidden = false;
    return;
  }
  audio.onplay = () => {
    state.aiSpeaking = true;
    setContinuousStatus('AI正在提问', 'AI说完后自动开始聆听', 'speaking');
  };
  audio.onended = begin;
  audio.onerror = () => {
    state.aiSpeaking = false;
    setContinuousStatus('AI语音暂时无法播放', '请启动语音服务，或点击下方链接开始回答', 'warning');
    if (fallback) fallback.hidden = false;
  };
  if (replay) replay.onclick = () => {
    discardCurrentRecording();
    if (fallback) fallback.hidden = true;
    state.aiSpeaking = true;
    setContinuousStatus('AI正在重新提问', '播放结束后继续聆听', 'speaking');
    audio.currentTime = 0;
    audio.play().catch(() => {
      state.aiSpeaking = false;
      if (fallback) fallback.hidden = false;
    });
  };
  audio.play().catch(() => {
    state.aiSpeaking = false;
    setContinuousStatus('等待开始对话', '点击下方链接开始回答', 'waiting');
    if (fallback) fallback.hidden = false;
  });
}

export async function startContinuousRecording() {
  if (state.aiSpeaking || state.continuousPaused || state.endingRecording
      || state.mediaRecorder?.state === 'recording' || state.session?.completed) return;
  try {
    if (!state.stream?.active) await ensureMicrophone();
    state.continuousMode = true;
    state.chunks = [];
    state.backchannels = [];
    state.discardRecording = false;
    state.endingRecording = false;
    state.mediaRecorder = createRecorder({
      timeslice: 1000,
      onData: event => { if (event.data.size) state.chunks.push(event.data); },
      onStop: uploadRecording,
    });
    startListeningMonitor({onSilence: finishContinuousTurn});
    setContinuousStatus('正在聆听', '请自然回答；停顿约3.5秒后自动进入下一轮', 'listening');
    const finish = document.querySelector('#finishTurn');
    if (finish) finish.disabled = false;
  } catch (error) {
    setContinuousStatus('无法使用麦克风', error.message, 'warning');
    toast(`无法录音：${error.message}`, true);
  }
}

export function finishContinuousTurn() {
  if (state.mediaRecorder?.state !== 'recording') return;
  if (!state.hasSpoken) return toast('还没有检测到回答，请先说话', true);
  state.endingRecording = true;
  stopListeningMonitor();
  setContinuousStatus('正在处理回答', '本地语音识别和Qwen正在选择下一步', 'processing');
  const finish = document.querySelector('#finishTurn');
  if (finish) finish.disabled = true;
  state.mediaRecorder.stop();
}

export function toggleContinuousPause() {
  const button = document.querySelector('#pauseContinuous');
  state.continuousPaused = !state.continuousPaused;
  if (state.continuousPaused) {
    discardCurrentRecording();
    setContinuousStatus('聆听已暂停', '暂停期间不会保存声音', 'paused');
    if (button) button.textContent = '继续聆听';
    const finish = document.querySelector('#finishTurn');
    if (finish) finish.disabled = true;
    return;
  }
  if (button) button.textContent = '暂停聆听';
  if (state.aiSpeaking) setContinuousStatus('AI正在提问', 'AI说完后自动开始聆听', 'speaking');
  else startContinuousRecording();
}
