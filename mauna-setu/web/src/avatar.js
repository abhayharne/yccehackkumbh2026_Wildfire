// Patient playback. Prefer complete recorded sequences and keep unverified
// 3D studies visibly separate from them. Captions always remain available.
import {playbackMode} from './avatar/motions.js';
import {render} from './skeleton.js';
import {now} from './latency.js';
import {renderChips} from './chips.js';
import {CLINICAL_SIGNS} from './gloss.js';

const GROUP_OF = [...Array(21).fill(0), ...Array(21).fill(1), ...Array(11).fill(2), ...Array(30).fill(3)];
const WIDTH = 4 + 83 * 2;
const GAP = 160, HOLD = 800, PAUSE = 350, BROW_LIFT = .02;
const MAX_QUEUE = 3;

function validLibrary(json) {
  if (!json || json.version !== 1 || json.width !== WIDTH || !Number.isInteger(json.frames) ||
      json.frames < 2 || json.frames > 200 || !(json.fps > 0) || !json.clips || typeof json.clips !== 'object') return null;
  const clips = new Map();
  for (const [gloss, data] of Object.entries(json.clips)) {
    if (!Array.isArray(data) || data.length !== json.frames * WIDTH || !data.every(Number.isFinite)) continue;
    clips.set(gloss, Float32Array.from(data));
  }
  return clips.size ? {frames: json.frames, fps: json.fps, aspect: json.aspect || 1, clips} : null;
}

function mix(a, b, t, out) {
  for (let k = 0; k < 4; k++) out[k] = t < .5 ? a[k] : b[k];
  for (let p = 0; p < 83; p++) {
    const both = a[GROUP_OF[p]] && b[GROUP_OF[p]];
    for (let c = 0; c < 2; c++) {
      const i = 4 + 2 * p + c;
      out[i] = both ? a[i] + (b[i] - a[i]) * t : (t < .5 ? a[i] : b[i]);
    }
  }
}

export function createAvatar({canvas, figure, chipBox, note, badge, label, onIdle = () => {}, onAvailability = () => {}}) {
  let draw = null;
  const frame = new Float32Array(256);
  const blend = new Float32Array(WIDTH);
  let library = null, loading = null, queue = [], current = null, raf = 0, rate = 1.25, last = null, chips = [];
  let generation = 0;
  const mark = state => { canvas.dataset.state = state; };
  mark('idle');

  function describe() {
    const recorded = CLINICAL_SIGNS.filter(g => library?.clips.has(g)).length;
    const count = recorded ? recorded + ' of ' + CLINICAL_SIGNS.length + ' signs recorded. ' : 'No recorded sign motion. ';
    note.textContent = count + (draw ?
      'The 3D demo approximates HELLO, YOU, HEAD, PAIN and FEVER. A fluent ISL signer has yet to verify these movements. ' :
      '3D unavailable. ') + 'Read the full captions. Missing motions use text only.';
  }
  let idleMessage = '';
  function idle(message = '') {
    idleMessage = message;
    render(canvas, null);
    figure.hidden = !draw;
    draw?.();
    badge.textContent = draw ? '3D demo · Unverified ISL' : 'Sign playback';
    label.textContent = message || (draw ? '' : 'Waiting for the doctor');
    canvas.dataset.mode = 'idle';
  }
  function disable3D() {
    draw = null;
    onAvailability(false);
    describe();
    figure.hidden = true;
    if (current?.mode === 'demo') current.mode = 'text';
    if (!current) idle(idleMessage);
  }
  function load() {
    loading ??= Promise.all([
      fetch('/src/avatar/clips.json', {cache: 'no-store'})
        .then(r => r.ok && r.status !== 204 ? r.json() : null).then(validLibrary).catch(() => null),
      import('./avatar/rig.js').then(m => m.createRig(figure, disable3D)).catch(() => null),
    ]).then(([lib, rig]) => {
      library = lib;
      draw = rig;
      describe();
      onAvailability(Boolean(draw));
      idle(idleMessage);
    });
    return loading;
  }

  function timeline(item) {
    const mode = playbackMode(item, library, Boolean(draw));
    const parts = [];
    let t = 0, chip = 0;
    const push = part => { parts.push({...part, start: t, end: t + part.ms}); t += part.ms; };
    item.sentences.forEach((sentence, si) => {
      if (si) push({kind: 'pause', ms: PAUSE});
      let before = null;
      const liftBrows = sentence.question && !sentence.questionWord;
      for (const gloss of sentence.glosses) {
        const clip = mode === 'recorded' ? library.clips.get(gloss) : null;
        if (before && clip) push({kind: 'blend', ms: GAP, from: before, to: clip, question: liftBrows});
        push({kind: 'sign', gloss, clip, chip: chip++, question: liftBrows,
              ms: clip ? library.frames / library.fps * 1000 : mode === 'demo' ? 1600 : HOLD});
        before = clip;
      }
    });
    return {parts, total: t, mode};
  }

  function pose(part, local) {
    if (!library) return null;
    const n = library.frames;
    if (part.kind === 'sign' && part.clip) {
      const start = Math.min(n - 1, Math.floor(local * n)) * WIDTH;
      return part.clip.subarray(start, start + WIDTH);
    }
    if (part.kind === 'blend') {
      mix(part.from.subarray((n - 1) * WIDTH, n * WIDTH), part.to.subarray(0, WIDTH), local, blend);
      return blend;
    }
    return null;
  }

  function paint(part, local) {
    const {mode, item} = current;
    canvas.dataset.mode = mode;
    const isSign = part?.kind === 'sign';
    const title = {demo:'3D demo · Unverified ISL', recorded:'Recorded motion', text:'Text only'}[mode];
    const titleText = (item.preview ? 'Preview · ' : '') + title;
    const subtitle = isSign ? mode === 'text' ? 'Read the full caption' : part.gloss : '';
    if (badge.textContent !== titleText) badge.textContent = titleText;
    if (label.textContent !== subtitle) label.textContent = subtitle;
    figure.hidden = mode !== 'demo';
    if (mode === 'demo') {
      draw(part?.gloss, local, part?.question);
      return isSign && local > 0;
    }
    const vector = part && pose(part, local);
    if (!vector) {
      render(canvas, null);
      if (isSign) {
        const ctx = canvas.getContext('2d');
        ctx.textAlign = 'center';
        ctx.fillStyle = '#ffe14a';
        ctx.font = '700 46px "Segoe UI",Arial,sans-serif';
        ctx.fillText(part.gloss, canvas.width / 2, canvas.height / 2, canvas.width - 24);
      }
      return false;
    }
    frame[0] = 1; frame[2] = library.aspect;
    for (let k = 0; k < 4; k++) frame[3 + k] = vector[k];
    for (let p = 0; p < 83; p++) { frame[7 + 3 * p] = vector[4 + 2 * p]; frame[8 + 3 * p] = vector[5 + 2 * p]; frame[9 + 3 * p] = 0; }
    // The demo uses a brow lift only for yes/no questions. The face points 0-9 are the two brows.
    if (part.question) for (let p = 53; p < 63; p++) frame[8 + 3 * p] -= BROW_LIFT;
    render(canvas, frame);
    return isSign && Boolean(vector[0] || vector[1]);
  }

  function highlight(index) {
    chips.forEach((chip, i) => chip.classList.toggle('on', i === index));
  }

  function begin(item) {
    render(canvas, null);
    mark('playing');
    current = {item, ...timeline(item), elapsed: 0, previous: null, shown: -2};
    chips = renderChips(chipBox, item.sentences, item.unknown);
    cancelAnimationFrame(raf);
    raf = requestAnimationFrame(step);
  }

  function finish() {
    if (current.item.preview) chipBox.replaceChildren();
    current = null;
    highlight(-1);
    const next = queue.shift();
    if (next) return begin(next);
    idle();
    mark('idle');
    onIdle();
  }

  function step(ts) {
    if (!current) return;
    // Apply speed changes only to future intervals, without jumping backwards.
    current.elapsed += (ts - (current.previous ?? ts)) * rate;
    current.previous = ts;
    const t = current.elapsed;
    if (t >= current.total) return finish();
    const part = current.parts.find(p => t >= p.start && t < p.end);
    const motion = paint(part, part ? (t - part.start) / (part.end - part.start) : 0);
    const chip = part?.kind === 'sign' ? part.chip : -1;
    if (chip !== current.shown) { current.shown = chip; highlight(chip); }
    if (motion && !current.fired) { current.fired = true; current.item.onStart?.(now(), !current.item.waited); }
    raf = requestAnimationFrame(step);
  }

  return {
    load,
    has3D: () => Boolean(draw),
    canReplay: () => Boolean(last),
    preview(result) {
      if (!draw || result.fallback || (current && !current.item.preview)) return;
      begin({u: -1, preview: true, sentences: result.sentences});
    },
    // A revised transcript for the same utterance replaces it instead of signing both versions.
    enqueue(item) {
      const expected = generation;
      load().then(() => {
        if (generation !== expected) return;
        if (current?.item.preview) {
          cancelAnimationFrame(raf);
          current = null;
        }
        last = item.u >= 0 ? item : last;
        if (current?.item.u === item.u && item.u >= 0) {
          item.onStart = current.fired ? undefined : item.onStart;
          return begin(item);
        }
        // Playback that queued behind another sentence says nothing about processing delay.
        item.waited = Boolean(current) || queue.length > 0;
        queue = queue.filter(q => q.u !== item.u || item.u < 0);
        queue.push(item);
        if (queue.length > MAX_QUEUE) queue.shift();
        if (!current) begin(queue.shift());
      });
    },
    replay() {
      if (last) this.enqueue({...last, u: -1, onStart: undefined});
    },
    setRate(value) { if (value > 0 && value <= 3) rate = value; },
    captionOnly(text) {
      this.stop();
      chipBox.textContent = 'Caption only. ' + text;
      idleMessage = label.textContent = 'Read the full caption';
    },
    stop() {
      generation++;
      cancelAnimationFrame(raf);
      current = null;
      queue = [];
      last = null;
      chips = [];
      chipBox.replaceChildren();
      idle();
      mark('idle');
      onIdle();
    },
  };
}
