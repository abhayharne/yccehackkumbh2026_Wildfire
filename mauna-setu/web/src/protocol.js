// Structured messages on the reliable "msg" channel. Every field is checked and copied, so a
// malformed or hostile peer cannot inject unexpected keys or oversized text into the interface.
export const MAX_BYTES = 4096;

export function encode(packet) {
  return new TextEncoder().encode(JSON.stringify(packet));
}

const num = (v, lo, hi) => typeof v === 'number' && Number.isFinite(v) && v >= lo && v <= hi;
const str = (v, max) => typeof v === 'string' && v.length <= max;
const EPOCH = [1e12, 4e12];

function approved(p) {
  if (!str(p.text, 500) || !p.text) return null;
  const out = {type: 'approved', text: p.text, practice: p.practice === true};
  if (str(p.location, 24) && p.location) out.location = p.location;
  if (Array.isArray(p.words) && p.words.length <= 24 &&
      p.words.every(w => w && str(w.gloss, 32) && num(w.score, 0, 100))) {
    out.words = p.words.map(w => ({gloss: w.gloss, score: Math.round(w.score), picked: w.picked === true}));
  }
  const t = p.timing;
  // Latency samples only come from live signing, never from labelled practice examples.
  if (!out.practice && t && num(t.recognizerMs, 0, 60000) && num(t.reviewMs, 0, 3.6e6) && num(t.sentAt, ...EPOCH)) {
    out.timing = {recognizerMs: t.recognizerMs, reviewMs: t.reviewMs, sentAt: t.sentAt};
  }
  return out;
}

function caption(p) {
  if (!str(p.text, 500) || !Number.isInteger(p.u) || p.u < 0 || !num(p.at, ...EPOCH) || !num(p.sentAt, ...EPOCH))
    return null;
  return {type: 'caption', u: p.u, text: p.text, final: p.final === true, typed: p.typed === true,
          at: p.at, sentAt: p.sentAt};
}

function signs(p) {
  if (!str(p.text, 500) || !Number.isInteger(p.u) || p.u < 0 || !num(p.at, ...EPOCH) || !num(p.sentAt, ...EPOCH) ||
      !Array.isArray(p.s) || p.s.length > 8 || !Array.isArray(p.unk) || p.unk.length > 20 ||
      !p.unk.every(w => str(w, 32))) return null;
  const s = [];
  for (const item of p.s) {
    if (!item || !Array.isArray(item.g) || item.g.length > 30 || !item.g.every(g => str(g, 32))) return null;
    s.push({g: [...item.g], q: item.q === 1 ? 1 : 0, n: item.n === 1 ? 1 : 0});
  }
  return {type: 'signs', u: p.u, text: p.text, s, unk: [...p.unk], at: p.at, sentAt: p.sentAt};
}

const READERS = {doctor: {approved}, patient: {caption, signs}};

export function parse(role, data) {
  if (!(data instanceof ArrayBuffer) || data.byteLength > MAX_BYTES) return null;
  let p;
  try { p = JSON.parse(new TextDecoder().decode(data)); } catch { return null; }
  if (!p || typeof p !== 'object') return null;
  const read = READERS[role]?.[p.type];
  return read ? read(p) : null;
}
