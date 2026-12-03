/** Shared application state and stable DOM roots. */

export const app = document.querySelector('#app');
export const serviceBadge = document.querySelector('#serviceBadge');
export const toastEl = document.querySelector('#toast');

export const initialState = () => ({
  session: null,
  mediaRecorder: null,
  chunks: [],
  stream: null,
  audioContext: null,
  audioSource: null,
  analyser: null,
  monitorFrame: null,
  recordStartedAt: 0,
  lastVoiceAt: 0,
  lastCueAt: 0,
  lastSemanticAt: 0,
  hasSpoken: false,
  backchannels: [],
  cueAudio: null,
  semanticRecorder: null,
  semanticChunks: [],
  semanticBusy: false,
  endingRecording: false,
  pendingUpload: null,
  uploadBusy: false,
  demoCues: [],
  services: {asr: false, tts: false, dialogue: false},
  continuousMode: false,
  continuousPaused: false,
  discardRecording: false,
  aiSpeaking: false,
  autoStopSilenceMs: 3500,
});

export const state = initialState();

export function resetState(overrides = {}) {
  for (const key of Object.keys(state)) delete state[key];
  Object.assign(state, initialState(), overrides);
  return state;
}

