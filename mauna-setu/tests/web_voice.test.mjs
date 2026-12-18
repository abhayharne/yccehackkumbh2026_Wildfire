import test from 'node:test';
import assert from 'node:assert/strict';
import {setupVoice} from '../web/src/voice.js';

// Feed synthetic browser recognition events without sending audio anywhere.
function fixture(t, localEngine) {
  let rec;
  const packets = [], elements = new Map();
  class Recognition {
    start() { rec = this; }
    abort() {}
  }
  function el(id) {
    if (!elements.has(id)) elements.set(id, {setAttribute() {}, append() {}, replaceChildren() {}});
    return elements.get(id);
  }
  globalThis.window = {SpeechRecognition: Recognition};
  globalThis.document = {getElementById: el, createElement() { return {}; }};
  t.after(() => { delete globalThis.window; delete globalThis.document; });
  el('speechMode').value = localEngine ? 'hi' : 'browser';
  const stream = {getAudioTracks: () => [{enabled:true}]};
  const voice = setupVoice({send: packet => packets.push(packet), getStream: () => stream, localEngine});
  voice.setReady(true);
  const started = el('talk').onclick();
  function speech(transcript, isFinal) {
    rec.onresult({resultIndex: 0, results: [{0: {transcript}, isFinal}]});
  }
  return {packets, voice, speech, el, stream, started, browserStarted: () => Boolean(rec)};
}

test('interim captions stay live through pauses and only final wording produces signs', async t => {
  const {speech, packets, voice} = fixture(t);
  speech('You have a fever', false);
  await new Promise(resolve => setTimeout(resolve, 500));
  assert.deepEqual(packets.map(p => p.type), ['caption']);
  assert.equal(packets[0].final, false);
  speech('You have no fever', true);
  speech('You have no fever', true);
  assert.deepEqual(packets.map(p => p.type), ['caption', 'caption', 'signs']);
  assert.equal(packets[1].final, true);
  assert.equal(packets[0].u, packets[2].u);
  assert.deepEqual(packets[2].s[0], {g:['YOU','FEVER','NO'], q:0, n:1});
  voice.stop();
  speech('Hello', true);
  assert.equal(packets.length, 3);
});

test('a medication instruction keeps its full caption without triggering partial playback', t => {
  const {speech, packets, el} = fixture(t);
  const text = 'Do not take 0.5 mg after food.';
  speech(text, true);
  assert.equal(packets[0].text, text);
  assert.equal(packets[1].text, text);
  assert.deepEqual(packets[1].s, []);
  assert.match(el('noSign').textContent, /Caption only/);
});

test('the doctor gets an explicit notice beyond the caption transport limit', t => {
  const {speech, packets, el} = fixture(t);
  speech('x'.repeat(501), true);
  assert.equal(packets.length, 0);
  assert.match(el('voiceState').textContent, /too long/);
});

function localFixture(t, start = async () => {}) {
  const engines = [];
  const f = fixture(t, options => {
    const engine = {
      ...options, start, finish: async () => {},
      cancel() { this.cancelled = true; },
      say(text, reason = 'pause', captionOnly = false) {
        this.onResult({id: 1, reason, captionOnly, at: Date.now()}, {text, server_ms: 345});
      },
    };
    engines.push(engine);
    return engine;
  });
  return {...f, engines};
}

test('local Whisper reuses the call stream, updates the draft and publishes final glosses', async t => {
  const {engines, stream, packets, started, el} = localFixture(t);
  await started;
  const [engine] = engines;
  assert.equal(engine.language, 'hi');
  assert.equal(engine.stream, stream);
  engine.say('Do you have', 'draft');
  assert.equal(packets.length, 1);
  assert.equal(packets[0].final, false);
  engine.say('Do you have a fever?');
  assert.equal(packets[0].u, packets[1].u);
  assert.equal(packets[1].final, true);
  assert.deepEqual(packets[2].s[0].g, ['YOU','FEVER']);
  assert.match(el('voiceState').textContent, /345 ms/);
  await el('talk').onclick();
  assert.ok(engine.cancelled);
  el('speechMode').value = 'en';
  await el('talk').onclick();
  assert.equal(engines[1].language, 'en');
});

test('muting and changing peers discard late replies and never automatically resume', async t => {
  const {engines, voice, packets, started, el} = localFixture(t);
  await started;
  engines[0].say('You have fever', 'draft');
  voice.setMuted(true);
  assert.ok(engines[0].cancelled);
  assert.ok(el('talk').disabled);
  assert.equal(packets[1].text, 'Caption incomplete. Please repeat.');
  assert.deepEqual(packets[2].s, []);
  voice.setMuted(false);
  assert.equal(engines.length, 1);
  await el('talk').onclick();
  engines[0].say('No fever');
  voice.setReady(false);
  voice.setReady(true);
  engines[1].say('Hello');
  assert.equal(packets.length, 3);
});

test('a forced split or medication instruction sends captions without movement', async t => {
  const {engines, packets, started} = localFixture(t);
  await started;
  engines[0].say('You have fever', 'split', true);
  engines[0].say('Do not take medicine tonight.');
  assert.deepEqual(packets.map(p => p.type), ['caption', 'signs', 'caption', 'signs']);
  assert.deepEqual(packets[1].s, []);
  assert.deepEqual(packets[3].s, []);
  assert.notEqual(packets[0].u, packets[2].u);
});

test('a failed local engine keeps typing available without starting online speech', async t => {
  const {el, started, browserStarted} = localFixture(t, async () => { throw Error('offline'); });
  await started;
  assert.equal(browserStarted(), false);
  assert.equal(el('typedSend').disabled, false);
  assert.equal(el('speechMode').disabled, false);
  assert.match(el('voiceState').textContent, /Local Whisper unavailable/);
});
