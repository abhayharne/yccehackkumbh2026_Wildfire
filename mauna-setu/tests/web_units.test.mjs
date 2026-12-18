import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {gloss, toWire, VOCAB} from '../web/src/gloss.js';
import {encode, parse} from '../web/src/protocol.js';
import {Clock, Meter, Stats, percentile, verdict} from '../web/src/latency.js';

const flat = text => gloss(text).glosses.join(' ');
const buffer = packet => encode(packet).buffer;

test('gloss vocabulary is exactly the recorded clinical signs', () => {
  const signs = JSON.parse(readFileSync(new URL('../data/clinical_signs.json', import.meta.url), 'utf8'));
  assert.deepEqual([...VOCAB].sort(), Object.values(signs).flat().sort());
});

test('doctor sentences become SOV glosses', () => {
  assert.equal(flat('Do you have fever?'), 'YOU FEVER');
  assert.equal(flat('Are you allergic to any medicine?'), 'YOU MEDICINE ALLERGY');
  // Like the patient-side patterns, a subject pronoun before a body part is dropped.
  assert.equal(flat('I have a headache for two days'), 'HEAD PAIN TWO DAY');
  assert.equal(flat('Do you have pain in your chest?'), 'YOU CHEST PAIN');
  assert.equal(flat('My stomach hurts since yesterday'), 'STOMACH PAIN YESTERDAY');
  assert.equal(flat('sore throat'), 'THROAT PAIN');
  assert.equal(flat('Please take this medicine in the morning'), 'MEDICINE MORNING TAKE');
  assert.equal(flat('Can you breathe? Any shortness of breath?'), 'YOU BREATHE-DIFFICULT');
});

test('questions and negation are flagged, not guessed', () => {
  assert.equal(gloss('Do you have fever?').question, true);
  assert.equal(gloss('You have fever.').question, false);
  assert.equal(gloss('How many days').question, true);
  assert.equal(flat("I don't have any allergy"), 'I ALLERGY NO');
  assert.equal(flat('No.'), 'NO');
  assert.equal(gloss("No pain").sentences[0].negated, true);
});

test('words without a sign are reported', () => {
  const result = gloss('Take this medicine twice a day');
  assert.equal(result.glosses.join(' '), 'MEDICINE DAY TAKE');
  assert.deepEqual(result.unknown, ['twice']);
  assert.deepEqual(gloss('आपको बुखार है').unknown.length > 0, true);
  assert.deepEqual(gloss('').sentences, []);
});

test('several sentences are kept separate and every gloss is a known sign', () => {
  const result = gloss('Hello. Do you have a cough? Thank you');
  assert.deepEqual(result.sentences.map(s => s.glosses), [['HELLO'], ['YOU', 'COUGH'], ['THANK-YOU']]);
  for (const text of ['Hello', 'give me medicine for two days', 'tummy ache and vomiting at night',
      'injection tomorrow', 'you are pregnant', 'diabetic? any bleeding', 'good morning sir']) {
    for (const g of gloss(text).glosses) assert.ok(VOCAB.includes(g), `${text} -> ${g}`);
  }
  const wire = toWire(result);
  assert.equal(wire.s[1].q, 1);
  assert.deepEqual(wire.s[1].g, ['YOU', 'COUGH']);
});

test('protocol accepts only the packets each role expects', () => {
  const t = Date.now();
  const caption = {type: 'caption', u: 3, text: 'Hello', final: false, at: t, sentAt: t};
  assert.equal(parse('patient', buffer(caption)).text, 'Hello');
  assert.equal(parse('doctor', buffer(caption)), null);
  const approved = {type: 'approved', text: 'I have stomach pain.', location: 'STOMACH', practice: false,
    words: [{gloss: 'STOMACH', score: 91.4}], timing: {recognizerMs: 700, reviewMs: 2000, sentAt: t}, extra: 'x'};
  const got = parse('doctor', buffer(approved));
  assert.equal(got.timing.recognizerMs, 700);
  assert.equal('extra' in got, false);
  assert.equal(got.words[0].score, 91);
  assert.equal(parse('patient', buffer(approved)), null);
});

test('protocol rejects oversize, malformed and practice latency data', () => {
  const t = Date.now();
  assert.equal(parse('patient', buffer({type: 'caption', u: 1, text: 'x'.repeat(501), at: t, sentAt: t})), null);
  assert.equal(parse('patient', buffer({type: 'caption', u: -1, text: 'x', at: t, sentAt: t})), null);
  assert.equal(parse('patient', buffer({type: 'caption', u: 1, text: 'x', at: NaN, sentAt: t})), null);
  assert.equal(parse('patient', new TextEncoder().encode('{nope').buffer), null);
  assert.equal(parse('patient', 'text'), null);
  assert.equal(parse('patient', new ArrayBuffer(5000)), null);
  assert.equal(parse('patient', buffer({type: 'signs', u: 1, text: 'x', s: [{g: ['A', 5]}], unk: [], at: t, sentAt: t})), null);
  const practice = {type: 'approved', text: 'ok', practice: true, timing: {recognizerMs: 1, reviewMs: 1, sentAt: t}};
  assert.equal(parse('doctor', buffer(practice)).timing, undefined);
  const bad = {type: 'approved', text: 'ok', timing: {recognizerMs: -1, reviewMs: 1, sentAt: t}};
  assert.equal(parse('doctor', buffer(bad)).timing, undefined);
});

test('percentiles use nearest rank', () => {
  assert.equal(percentile([], 50), null);
  assert.equal(percentile([5], 95), 5);
  const values = Array.from({length: 20}, (_, i) => (i + 1) * 100);
  assert.equal(percentile(values, 50), 1000);
  assert.equal(percentile(values, 95), 1900);
});

test('stats reject garbage and the verdict waits for enough samples', () => {
  const s = new Stats(3);
  for (const bad of [NaN, Infinity, -1000, 1e9]) assert.equal(s.add(bad), false);
  for (const v of [100, 200, 300, 400]) s.add(v);
  assert.deepEqual(s.values, [200, 300, 400]);
  assert.equal(verdict({n: 4, p95: 1}, 1500), 'collecting');
  assert.equal(verdict({n: 5, p95: 1400}, 1500), 'pass');
  assert.equal(verdict({n: 5, p95: 1600}, 1500), 'fail');
  assert.equal(verdict({n: 50, p95: 9999}, undefined), 'info');
});

test('clock recovers a known offset and prefers the lowest round trip', () => {
  // Doctor clock runs 5000 ms ahead of the patient. Network delay is 40 ms each way.
  let patientNow = 1e12, queue = [];
  const doctorSkew = 5000;
  const patient = new Clock({send: m => queue.push(['doctor', m]), time: () => patientNow});
  const doctor = new Clock({send: m => queue.push(['patient', m]), time: () => patientNow + doctorSkew});
  const pump = delay => {
    while (queue.length) {
      const [to, message] = queue.shift();
      patientNow += delay;
      (to === 'doctor' ? doctor : patient).receive(message);
    }
  };
  for (const delay of [200, 40, 120]) { patient.ping(); pump(delay); }
  assert.equal(patient.ready, true);
  assert.ok(Math.abs(patient.offset - doctorSkew) < 1, `offset ${patient.offset}`);
  assert.ok(patient.rtt <= 81, `rtt ${patient.rtt}`);
});

test('clock ignores unsolicited or malformed messages and validates reports', () => {
  const clock = new Clock({send() {}, time: () => 1e12});
  assert.equal(clock.receive('not json'), null);
  assert.equal(clock.receive(JSON.stringify({k: 'pong', i: 99, t1: 1, t2: 2, t3: 3})), null);
  assert.equal(clock.ready, false);
  assert.deepEqual(clock.receive(JSON.stringify({k: 'lat', m: 'd2p_caption', v: 640})), {kind: 'd2p_caption', ms: 640});
  assert.equal(clock.receive(JSON.stringify({k: 'lat', m: '__proto__', v: 640})), null);
  assert.equal(clock.receive(JSON.stringify({k: 'lat', m: 'd2p_caption', v: 'fast'})), null);
});

test('meter summarises, ignores unknown metrics and writes safe CSV', () => {
  const meter = new Meter();
  for (const v of [900, 1000, 1100, 1200, 1300]) meter.record('p2d_machine', v);
  assert.equal(meter.record('nonsense', 5), false);
  assert.deepEqual(meter.summary('p2d_machine'), {n: 5, p50: 1100, p95: 1300, max: 1300});
  meter.record('d2p_caption', 321.26, 'reported', 'a "quoted", note');
  const lines = meter.csv().trim().split('\n');
  assert.equal(lines[0], 'time,source,metric,ms,note');
  assert.equal(lines.length, 7);
  assert.match(lines[6], /,reported,d2p_caption,321.3,"a ""quoted"", note"$/);
});
