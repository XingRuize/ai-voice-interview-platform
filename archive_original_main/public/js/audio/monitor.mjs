/** Voice activity monitoring and silence/semantic-cue scheduling. */

import {state} from '../state.mjs';
import {
  requestSemanticCue,
  startSemanticRecorder,
  stopCueAudio,
  stopSemanticRecorder,
} from './semantic-cues.mjs';

export function stopListeningMonitor() {
  if (state.monitorFrame) cancelAnimationFrame(state.monitorFrame);
  state.monitorFrame = null;
  if (state.audioSource) {
    try { state.audioSource.disconnect(); } catch {}
    state.audioSource = null;
  }
  state.analyser = null;
  stopCueAudio();
  stopSemanticRecorder();
}

export function startListeningMonitor({onSilence = () => {}} = {}) {
  stopListeningMonitor();
  state.backchannels = [];
  state.recordStartedAt = performance.now();
  state.lastVoiceAt = state.recordStartedAt;
  state.lastCueAt = 0;
  state.lastSemanticAt = 0;
  state.hasSpoken = false;
  state.semanticBusy = false;
  state.endingRecording = false;
  startSemanticRecorder();

  const AudioContextClass = window.AudioContext || window.webkitAudioContext;
  if (!AudioContextClass) throw new Error('当前浏览器不支持音频处理');
  state.audioContext ||= new AudioContextClass();
  state.audioSource = state.audioContext.createMediaStreamSource(state.stream);
  state.analyser = state.audioContext.createAnalyser();
  state.analyser.fftSize = 1024;
  state.audioSource.connect(state.analyser);
  const samples = new Uint8Array(state.analyser.fftSize);

  const tick = () => {
    if (state.mediaRecorder?.state !== 'recording' || !state.analyser) return;
    state.analyser.getByteTimeDomainData(samples);
    let sum = 0;
    for (const sample of samples) {
      const value = (sample - 128) / 128;
      sum += value * value;
    }
    const now = performance.now();
    if (Math.sqrt(sum / samples.length) > 0.025) {
      state.hasSpoken = true;
      state.lastVoiceAt = now;
      if (state.cueAudio && now - state.lastCueAt > 350) stopCueAudio();
    }
    const elapsed = now - state.recordStartedAt;
    const pause = now - state.lastVoiceAt;
    const sinceSemantic = now - state.lastSemanticAt;
    if (state.continuousMode && state.hasSpoken && elapsed > 2500
        && pause > state.autoStopSilenceMs && !state.endingRecording) {
      onSilence();
      return;
    }
    if (state.hasSpoken && elapsed > 6500 && pause > 750 && sinceSemantic > 8000
        && !state.semanticBusy && state.backchannels.length < 2) {
      requestSemanticCue();
    }
    state.monitorFrame = requestAnimationFrame(tick);
  };
  tick();
}
