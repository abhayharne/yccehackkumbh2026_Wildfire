// Input is mono PCM at 16 kHz, 320 samples per frame. Keep 240 ms of audio
// before each onset so quiet initial consonants are included.
const HISTORY = 12, PAUSE = 21, PREVIEW = 80, MAX = 450;

export class Phrases {
  constructor(emit) {
    this.emit = emit;
    this.id = 0;
    this.noise = 0.001;
    this.reset();
  }

  reset() {
    this.frames = [];
    this.active = false;
    this.loud = this.quiet = this.sincePreview = 0;
  }

  push(frame) {
    let power = 0;
    for (const sample of frame) power += sample * sample;
    const level = Math.sqrt(power / frame.length) / 32768;
    const voiced = level > Math.max(0.006, this.noise * (this.active ? 1.8 : 3));
    this.frames.push(frame);
    if (!this.active) {
      if (!voiced) this.noise = this.noise * 0.95 + level * 0.05;
      if (this.frames.length > HISTORY) this.frames.shift();
      this.loud = voiced ? this.loud + 1 : 0;
      if (this.loud < 2) return;
      this.active = true;
      this.id++;
    } else if (voiced) this.loud++;

    this.quiet = voiced ? 0 : this.quiet + 1;
    this.sincePreview++;
    if (this.quiet >= PAUSE) this.finish('pause');
    else if (this.frames.length >= MAX || (this.frames.length >= 375 && this.quiet >= 7)) {
      this.finish('split');
    } else if (this.sincePreview >= PREVIEW && voiced) {
      this.sincePreview = 0;
      this.emit(this.snapshot('draft'));
    }
  }

  snapshot(reason) {
    const pcm = new Int16Array(Math.max(4000, this.frames.length * 320));
    this.frames.forEach((frame, i) => pcm.set(frame, i * 320));
    return {id: this.id, reason, pcm, silenceMs: this.quiet * 20};
  }

  finish(reason = 'stop') {
    const item = this.active && this.loud >= 5 ? this.snapshot(reason) : null;
    this.reset();
    if (item) this.emit(item);
  }
}

// Only one inference in flight. Drafts are optional and never queue ahead
// of completed phrases. Backpressure stops capture instead of dropping words.
export class CaptionQueue {
  constructor(request, show, fail) {
    this.request = request;
    this.show = show;
    this.fail = fail;
    this.waiting = [];
    this.busy = false;
    this.latestFinal = 0;
    this.done = Promise.resolve();
  }

  add(item) {
    if (item.reason === 'draft') {
      if (this.busy) return;
    } else {
      if (this.waiting.length >= 4) throw Error('Caption backlog. Please repeat the last phrase.');
      this.latestFinal = item.id;
    }
    this.waiting.push(item);
    if (!this.busy) this.done = this.run();
  }

  async run() {
    this.busy = true;
    while (this.waiting.length) {
      const item = this.waiting.shift();
      try {
        const result = await this.request(item);
        if (item.reason !== 'draft' || item.id > this.latestFinal) this.show(item, result);
      } catch (error) {
        if (item.reason !== 'draft') this.fail(error);
      }
    }
    this.busy = false;
  }
}
