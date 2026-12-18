// Keep the microphone in the audio thread. Send 20 ms frames to the page and
// leave the output buffer silent so the microphone never plays through speakers.
class Capture extends AudioWorkletProcessor {
  constructor() {
    super();
    this.frame = new Int16Array(320);
    this.used = 0;
  }

  process(inputs) {
    const input = inputs[0][0];
    if (!input) return true;
    for (const sample of input) {
      this.frame[this.used++] = Math.max(-32768, Math.min(32767, sample * 32768));
      if (this.used === this.frame.length) {
        this.port.postMessage(this.frame, [this.frame.buffer]);
        this.frame = new Int16Array(320);
        this.used = 0;
      }
    }
    return true;
  }
}
registerProcessor('mauna-capture', Capture);
