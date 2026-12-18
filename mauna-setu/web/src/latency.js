// Step 10: clock sync between the two laptops, latency statistics and a CSV log.
// Everything here is plain logic so it can be unit-tested without a browser.
export const now = () => performance.timeOrigin + performance.now();

export const METRICS = [
  {kind: 'p2d_machine', label: 'Sign → doctor text (machine time)', target: 1500},
  {kind: 'p2d_tts', label: 'Sign → doctor voice starts', target: 1500},
  {kind: 'p2d_recognizer', label: 'Recognition incl. 0.6 s hands-down rule', sub: true},
  {kind: 'p2d_transport', label: 'Patient confirm → doctor screen', sub: true},
  {kind: 'p2d_review', label: 'Patient review time (human, excluded)', sub: true},
  {kind: 'd2p_caption', label: 'Doctor speech → patient caption', target: 1200},
  {kind: 'd2p_signs', label: 'Doctor speech → sign playback starts', target: 1200},
];
export const KINDS = new Set(METRICS.map(m => m.kind));
const MIN_SAMPLES = 5;

export function percentile(values, p) {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b);
  return sorted[Math.min(sorted.length - 1, Math.max(0, Math.ceil(p / 100 * sorted.length) - 1))];
}

export class Stats {
  constructor(limit = 200) { this.limit = limit; this.values = []; }
  add(ms) {
    // Small negatives come from clock-offset error. Anything wildly off is rejected outright.
    if (!Number.isFinite(ms) || ms < -250 || ms > 600000) return false;
    this.values.push(Math.max(0, ms));
    if (this.values.length > this.limit) this.values.shift();
    return true;
  }
  summary() {
    return {n: this.values.length, p50: percentile(this.values, 50), p95: percentile(this.values, 95),
            max: this.values.length ? Math.max(...this.values) : null};
  }
}

export function verdict(summary, target) {
  if (!target) return 'info';
  if (summary.n < MIN_SAMPLES) return 'collecting';
  return summary.p95 <= target ? 'pass' : 'fail';
}

const finite = v => typeof v === 'number' && Number.isFinite(v);

// NTP-style offset estimate over the reliable "ping" data channel.
// offset = remote clock - local clock. The lowest-round-trip sample is the most trustworthy.
export class Clock {
  constructor({send, time = now}) {
    this.send = send;
    this.time = time;
    this.seq = 0;
    this.sent = new Map();
    this.samples = [];
    this.timer = null;
    this.count = 0;
  }
  start() {
    this.stop();
    const tick = () => {
      this.ping();
      this.timer = setTimeout(tick, ++this.count < 6 ? 300 : 4000);
    };
    tick();
  }
  stop() { clearTimeout(this.timer); this.timer = null; this.count = 0; this.sent.clear(); }
  reset() { this.stop(); this.samples = []; }
  ping() {
    const i = ++this.seq, t1 = this.time();
    this.sent.set(i, t1);
    if (this.sent.size > 16) this.sent.delete(this.sent.keys().next().value);
    this.send(JSON.stringify({k: 'ping', i, t1}));
  }
  get best() { return this.samples.reduce((a, b) => (!a || b.rtt < a.rtt ? b : a), null); }
  get offset() { return this.best?.offset ?? 0; }
  get rtt() { return this.best?.rtt ?? null; }
  get ready() { return this.samples.length > 0; }
  // Returns a validated latency report from the peer, or null.
  receive(text) {
    let m;
    try { m = JSON.parse(text); } catch { return null; }
    if (!m || typeof m !== 'object') return null;
    if (m.k === 'ping' && Number.isInteger(m.i) && finite(m.t1)) {
      const t2 = this.time();
      this.send(JSON.stringify({k: 'pong', i: m.i, t1: m.t1, t2, t3: this.time()}));
    } else if (m.k === 'pong' && this.sent.has(m.i) && finite(m.t2) && finite(m.t3)) {
      const t4 = this.time(), t1 = this.sent.get(m.i);
      this.sent.delete(m.i);
      const rtt = (t4 - t1) - (m.t3 - m.t2);
      if (rtt >= 0 && rtt < 10000) {
        this.samples.push({rtt, offset: ((m.t2 - t1) + (m.t3 - t4)) / 2});
        if (this.samples.length > 8) this.samples.shift();
      }
    } else if (m.k === 'lat' && KINDS.has(m.m) && finite(m.v) && m.v >= -250 && m.v <= 600000) {
      return {kind: m.m, ms: m.v};
    }
    return null;
  }
}

export class Meter {
  constructor() { this.stats = new Map(); this.rows = []; this.onChange = null; }
  record(kind, ms, source = 'local', note = '') {
    if (!KINDS.has(kind)) return false;
    const stats = this.stats.get(kind) ?? this.stats.set(kind, new Stats()).get(kind);
    if (!stats.add(ms)) return false;
    this.rows.push({time: new Date().toISOString(), source, kind, ms: Math.round(ms * 10) / 10, note});
    if (this.rows.length > 5000) this.rows.shift();
    this.onChange?.();
    return true;
  }
  summary(kind) { return (this.stats.get(kind) ?? new Stats()).summary(); }
  csv() {
    const cell = v => /[",\n]/.test(String(v)) ? '"' + String(v).replaceAll('"', '""') + '"' : String(v);
    return ['time,source,metric,ms,note', ...this.rows.map(r =>
      [r.time, r.source, r.kind, r.ms, r.note].map(cell).join(','))].join('\n') + '\n';
  }
}

// DOM rendering. Only text nodes are used, never HTML.
export function renderMeter(meter, tbody) {
  const rows = METRICS.map(({kind, label, target, sub}) => {
    const s = meter.summary(kind), state = verdict(s, target);
    const tr = document.createElement('tr');
    tr.dataset.kind = kind;
    tr.dataset.state = state;
    if (sub) tr.className = 'sub';
    const fmt = v => v == null ? '–' : (v / 1000).toFixed(2) + ' s';
    const text = {pass: 'Within target', fail: 'Over target', collecting: `Collecting (${s.n}/${MIN_SAMPLES})`, info: 'Info'}[state];
    for (const value of [label, target ? '< ' + (target / 1000).toFixed(1) + ' s' : '', String(s.n), fmt(s.p50), fmt(s.p95), text]) {
      const td = document.createElement('td');
      td.textContent = value;
      tr.append(td);
    }
    return tr;
  });
  tbody.replaceChildren(...rows);
}
