/** Resilient recording upload and answer submission hand-off. */

import {api, requestId, sleep} from '../core/api-client.mjs';
import {setContinuousStatus, toast} from '../core/ui.mjs';
import {state} from '../state.mjs';

const callbacks = {
  renderInterview: () => {},
  restartContinuousRecording: () => {},
  redo: () => {},
  submitAnswer: () => {},
};

export function configureUploadCallbacks(values) {
  Object.assign(callbacks, values);
}

export async function uploadAudioWithRetry(pending) {
  let lastError;
  for (let attempt = 1; attempt <= 3; attempt += 1) {
    try {
      return await api(`/api/sessions/${state.session.session_id}/audio`, {
        method: 'POST',
        headers: {
          'Content-Type': pending.blob.type,
          'X-Backchannels': pending.encoded,
          'X-Upload-Id': pending.uploadId,
        },
        body: pending.blob,
      });
    } catch (error) {
      lastError = error;
      if (!error.retryable || attempt === 3) break;
      setContinuousStatus(
        '上传连接不稳定',
        `正在进行第 ${attempt + 1} 次重试，录音不会丢失`,
        'processing',
      );
      await sleep(attempt * 1200);
    }
  }
  throw lastError;
}

export async function uploadRecording() {
  if (state.discardRecording) return;
  const mimeType = state.mediaRecorder?.mimeType || 'audio/webm';
  const blob = new Blob(state.chunks, {type: mimeType});
  if (!blob.size) {
    state.endingRecording = false;
    toast('没有录到声音，请再试一次', true);
    return callbacks.restartContinuousRecording();
  }
  const encoded = btoa(unescape(encodeURIComponent(JSON.stringify(state.backchannels))));
  state.pendingUpload = {
    blob,
    encoded,
    uploadId: requestId(),
    uploadResult: null,
    responseCount: (state.session.responses || []).length,
  };
  await sendPendingRecording();
}

async function submitRecognisedAnswer(pending, correctedText) {
  try {
    return await api(`/api/sessions/${state.session.session_id}/answer`, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({corrected_text: correctedText}),
    });
  } catch (answerError) {
    try {
      const latest = await api(`/api/sessions/${state.session.session_id}`);
      if ((latest.responses || []).length > pending.responseCount) return latest;
    } catch {}
    throw answerError;
  }
}

function showUploadRetry(error) {
  toast(error.message, true);
  state.endingRecording = false;
  if (state.continuousMode) {
    setContinuousStatus(
      '录音已保留，尚未上传成功',
      '确认启动窗口仍在运行，然后点击“重试上传”',
      'warning',
    );
    const finish = document.querySelector('#finishTurn');
    if (finish) {
      finish.disabled = false;
      finish.textContent = '重试上传';
      finish.onclick = sendPendingRecording;
    }
    return;
  }
  const button = document.querySelector('#recordButton');
  if (!button) return;
  button.disabled = false;
  button.classList.remove('recording');
  button.innerHTML = '重试<br>上传';
  button.onclick = sendPendingRecording;
  const hint = document.querySelector('#recordHint');
  if (hint) hint.textContent = '录音仍保留在本页，请检查服务后重试上传';
}

export async function sendPendingRecording() {
  const pending = state.pendingUpload;
  if (!pending || state.uploadBusy) return;
  state.uploadBusy = true;
  const finish = document.querySelector('#finishTurn');
  if (finish) finish.disabled = true;
  try {
    setContinuousStatus('正在处理回答', '正在上传录音并进行本地语音识别', 'processing');
    const result = pending.uploadResult || await uploadAudioWithRetry(pending);
    pending.uploadResult = result;
    if (state.continuousMode) {
      const correctedText = String(result.asr_text || '').trim();
      if (!correctedText) {
        state.pendingUpload = null;
        state.endingRecording = false;
        toast('没有识别到清晰语音，请再说一次', true);
        return callbacks.restartContinuousRecording();
      }
      setContinuousStatus('正在理解回答', 'Qwen正在决定追问或进入下一题', 'processing');
      state.session = await submitRecognisedAnswer(pending, correctedText);
      state.pendingUpload = null;
      state.endingRecording = false;
      return callbacks.renderInterview();
    }

    state.pendingUpload = null;
    const recordPanel = document.querySelector('#recordPanel');
    const transcriptPanel = document.querySelector('#transcriptPanel');
    const transcript = document.querySelector('#transcriptText');
    if (recordPanel) recordPanel.hidden = true;
    if (transcriptPanel) transcriptPanel.hidden = false;
    if (transcript) transcript.value = result.asr_text;
    const redoButton = document.querySelector('#redoButton');
    const submitButton = document.querySelector('#submitAnswer');
    if (redoButton) redoButton.onclick = callbacks.redo;
    if (submitButton) submitButton.onclick = callbacks.submitAnswer;
    toast(`已识别 ${result.duration_seconds} 秒录音`);
  } catch (error) {
    showUploadRetry(error);
  } finally {
    state.uploadBusy = false;
  }
}
