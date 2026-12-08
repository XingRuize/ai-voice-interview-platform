// AudioWorklet: microphone -> mono 16 kHz int16, posted in 100 ms frames (1600 samples) with the frame RMS.
class Capture16k extends AudioWorkletProcessor {
  constructor() {
    super();
    this.step = sampleRate / 16000;                 // input samples per output sample
    const rc = 1 / (2 * Math.PI * 6800), dt = 1 / sampleRate;
    this.a = dt / (rc + dt);                        // two cascaded one-pole low-pass filters (anti-aliasing)
    this.l1 = 0; this.l2 = 0; this.prev = 0;
    this.k = 0; this.t = 0;                         // k: index of current input sample; t: next output position
    this.frame = new Int16Array(1600); this.n = 0; this.ss = 0;
  }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (!ch) return true;
    for (let i = 0; i < ch.length; i++) {
      this.l1 += this.a * (ch[i] - this.l1);
      this.l2 += this.a * (this.l1 - this.l2);
      const x = this.l2;
      while (this.t <= this.k) {                    // output sample lies between input k-1 and k
        let y = this.prev + (x - this.prev) * (this.t - this.k + 1);
        y = y > 1 ? 1 : y < -1 ? -1 : y;
        this.frame[this.n++] = y < 0 ? y * 32768 : y * 32767;
        this.ss += y * y;
        if (this.n === 1600) {
          // t: audio clock at the end of the frame (interview.js turns it into the capture time sent with the frame)
          this.port.postMessage({ pcm: this.frame.buffer, rms: Math.sqrt(this.ss / 1600), t: currentTime + (i + 1) / sampleRate },
                                [this.frame.buffer]);
          this.frame = new Int16Array(1600); this.n = 0; this.ss = 0;
        }
        this.t += this.step;
      }
      this.prev = x; this.k++;
    }
    this.t -= this.k; this.k = 0;
    return true;
  }
}
registerProcessor('capture16k', Capture16k);
