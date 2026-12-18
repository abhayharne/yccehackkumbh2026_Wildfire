import test from 'node:test';
import assert from 'node:assert/strict';
import {setupVoice} from '../web/src/voice.js';

// Feed synthetic browser recognition events without sending audio anywhere.
function fixture(t) {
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
  const voice = setupVoice({send: packet => packets.push(packet)});
  voice.setReady(true);
  el('talk').onclick();
  function speech(transcript, isFinal) {
    rec.onresult({resultIndex: 0, results: [{0: {transcript}, isFinal}]});
  }
  return {packets, voice, speech, el};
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
