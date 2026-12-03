/** Public audio facade. Implementation details live in focused modules. */

import {state} from '../state.mjs';
import {
  configureContinuousTurn,
  discardCurrentRecording,
  finishContinuousTurn,
  startContinuousRecording,
  toggleContinuousPause,
} from './continuous.mjs';
import {requestMicrophone, stopMicrophoneTracks} from './media.mjs';
import {redo, toggleRecording} from './manual.mjs';
import {startListeningMonitor, stopListeningMonitor} from './monitor.mjs';
import {
  playBackchannel,
  processSemanticWindow,
  requestSemanticCue,
  startSemanticRecorder,
} from './semantic-cues.mjs';
import {
  configureUploadCallbacks,
  sendPendingRecording,
  uploadAudioWithRetry,
  uploadRecording,
} from './upload.mjs';

export function configureAudioCallbacks(values) {
  configureUploadCallbacks({
    ...values,
    restartContinuousRecording: startContinuousRecording,
  });
}

export function releaseMicrophone() {
  stopListeningMonitor();
  if (state.mediaRecorder?.state === 'recording') {
    state.mediaRecorder.onstop = null;
    state.mediaRecorder.stop();
  }
  stopMicrophoneTracks();
  state.mediaRecorder = null;
  state.pendingUpload = null;
  state.uploadBusy = false;
  state.continuousMode = false;
  state.continuousPaused = false;
  state.endingRecording = false;
  state.discardRecording = false;
  state.aiSpeaking = false;
}

export {
  configureContinuousTurn,
  discardCurrentRecording,
  finishContinuousTurn,
  playBackchannel,
  processSemanticWindow,
  redo,
  requestMicrophone,
  requestSemanticCue,
  sendPendingRecording,
  startContinuousRecording,
  startListeningMonitor,
  startSemanticRecorder,
  stopListeningMonitor,
  toggleContinuousPause,
  toggleRecording,
  uploadAudioWithRetry,
  uploadRecording,
};
