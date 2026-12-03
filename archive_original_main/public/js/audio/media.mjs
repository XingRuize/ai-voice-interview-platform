/** Low-level microphone and MediaRecorder construction. */

import {state} from '../state.mjs';

export function preferredMimeType() {
  return MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
    ? 'audio/webm;codecs=opus'
    : 'audio/webm';
}

export async function requestMicrophone() {
  if (!navigator.mediaDevices?.getUserMedia) {
    throw new Error('当前浏览器不支持麦克风录音');
  }
  const AudioContextClass = window.AudioContext || window.webkitAudioContext;
  if (!AudioContextClass) throw new Error('当前浏览器不支持音频处理');
  state.audioContext ||= new AudioContextClass();
  if (state.audioContext.state === 'suspended') await state.audioContext.resume();
  state.stream = await navigator.mediaDevices.getUserMedia({
    audio: {channelCount: 1, echoCancellation: true, noiseSuppression: true},
  });
  return state.stream;
}

export async function ensureMicrophone() {
  if (!state.stream?.active) await requestMicrophone();
  return state.stream;
}

export function createRecorder({onData, onStop, timeslice} = {}) {
  const recorder = new MediaRecorder(state.stream, {mimeType: preferredMimeType()});
  if (onData) recorder.ondataavailable = onData;
  if (onStop) recorder.onstop = onStop;
  timeslice === undefined ? recorder.start() : recorder.start(timeslice);
  return recorder;
}

export function stopMicrophoneTracks() {
  state.stream?.getTracks().forEach(track => track.stop());
  state.stream = null;
}
