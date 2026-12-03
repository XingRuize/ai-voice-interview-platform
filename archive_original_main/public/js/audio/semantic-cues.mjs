/** Semantic listening windows and short neutral backchannel playback. */

import {api} from '../core/api-client.mjs';
import {state} from '../state.mjs';
import {preferredMimeType} from './media.mjs';

function removeBackchannel(row) {
  state.backchannels = state.backchannels.filter(item => item !== row);
}

export function stopCueAudio() {
  if (state.cueAudio) state.cueAudio.pause();
  state.cueAudio = null;
}

export function playBackchannel(key, semantic = {}) {
  if (state.backchannels.length >= 2 || state.cueAudio || !key || key === 'none') return;
  const audio = new Audio(`/api/backchannel/audio?key=${encodeURIComponent(key)}`);
  const now = performance.now();
  const row = {
    key,
    at_seconds: (now - state.recordStartedAt) / 1000,
    semantic_source: semantic.source || 'qwen',
    semantic_reason: semantic.reason || '',
    partial_text: semantic.partial_text || '',
  };
  state.cueAudio = audio;
  state.lastCueAt = now;
  state.backchannels.push(row);
  audio.onended = () => { state.cueAudio = null; };
  audio.onerror = () => { state.cueAudio = null; removeBackchannel(row); };
  audio.play().catch(() => { state.cueAudio = null; removeBackchannel(row); });
}

export function startSemanticRecorder() {
  if (state.endingRecording || state.mediaRecorder?.state !== 'recording') return;
  const mimeType = preferredMimeType();
  state.semanticChunks = [];
  const recorder = new MediaRecorder(state.stream, {mimeType});
  state.semanticRecorder = recorder;
  recorder.ondataavailable = event => {
    if (event.data.size) state.semanticChunks.push(event.data);
  };
  recorder.onstop = () => processSemanticWindow(new Blob(state.semanticChunks, {type: mimeType}));
  recorder.start();
}

export function stopSemanticRecorder() {
  if (state.semanticRecorder?.state === 'recording') {
    state.semanticRecorder.onstop = null;
    state.semanticRecorder.stop();
  }
  state.semanticRecorder = null;
}

export async function processSemanticWindow(blob) {
  if (state.endingRecording || !blob.size) {
    state.semanticBusy = false;
    return;
  }
  startSemanticRecorder();
  const keys = state.backchannels.map(item => item.key);
  const encoded = btoa(unescape(encodeURIComponent(JSON.stringify(keys))));
  try {
    const result = await api(`/api/sessions/${state.session.session_id}/live-check`, {
      method: 'POST',
      headers: {'Content-Type': blob.type, 'X-Prior-Cues': encoded},
      body: blob,
    });
    if (state.mediaRecorder?.state === 'recording' && result.cue !== 'none') {
      playBackchannel(result.cue, result);
    }
  } catch (error) {
    console.warn('实时语义回应暂不可用', error);
  } finally {
    state.semanticBusy = false;
  }
}

export function requestSemanticCue() {
  if (state.semanticBusy || state.semanticRecorder?.state !== 'recording' || state.backchannels.length >= 2) return;
  state.semanticBusy = true;
  state.lastSemanticAt = performance.now();
  state.semanticRecorder.stop();
}
