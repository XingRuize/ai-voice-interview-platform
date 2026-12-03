/** Manual record/transcript controls retained for non-continuous flows. */

import {toast} from '../core/ui.mjs';
import {state} from '../state.mjs';
import {createRecorder, ensureMicrophone} from './media.mjs';
import {startListeningMonitor, stopListeningMonitor} from './monitor.mjs';
import {uploadRecording} from './upload.mjs';

export async function toggleRecording() {
  const button = document.querySelector('#recordButton');
  if (state.mediaRecorder?.state === 'recording') {
    state.endingRecording = true;
    stopListeningMonitor();
    state.mediaRecorder.stop();
    if (button) {
      button.disabled = true;
      button.classList.remove('recording');
      button.innerHTML = '处理中';
    }
    const hint = document.querySelector('#recordHint');
    if (hint) hint.textContent = '正在转换录音并进行语音识别…';
    return;
  }
  try {
    if (!state.stream?.active) await ensureMicrophone();
    state.chunks = [];
    state.endingRecording = false;
    state.mediaRecorder = createRecorder({
      onData: event => { if (event.data.size) state.chunks.push(event.data); },
      onStop: uploadRecording,
    });
    startListeningMonitor();
    if (button) {
      button.classList.add('recording');
      button.innerHTML = '结束<br>录音';
    }
    const hint = document.querySelector('#recordHint');
    if (hint) hint.textContent = '正在录音；AI会根据已听到的内容给予中性回应';
  } catch (error) {
    toast(`无法录音：${error.message}`, true);
  }
}

export function redo() {
  const transcriptPanel = document.querySelector('#transcriptPanel');
  const recordPanel = document.querySelector('#recordPanel');
  const button = document.querySelector('#recordButton');
  if (transcriptPanel) transcriptPanel.hidden = true;
  if (recordPanel) recordPanel.hidden = false;
  if (button) {
    button.disabled = false;
    button.innerHTML = '开始<br>回答';
  }
  const hint = document.querySelector('#recordHint');
  if (hint) hint.textContent = '点击开始录音，再次点击结束';
}
