import test from 'node:test';
import assert from 'node:assert/strict';
import {Phrases, CaptionQueue} from '../mauna-setu/web/src/phrases.mjs';

function fixture() {
  const events = [];
  const phrases = new Phrases(item => events.push(item));
  function frames(count, amplitude = 0) {
    for (let i = 0; i < count; i++) phrases.push(new Int16Array(320).fill(amplitude));
  }
  return {events, phrases, frames};
}

test('silence and a short click do not trigger a request', () => {
  const {frames, events} = fixture();
  frames(150);
  frames(3, 5000);
  frames(40);
  assert.equal(events.length, 0);
});

test('short pause stays within a phrase, longer pause starts a new one', () => {
  const {frames, events} = fixture();
  frames(60, 20);
  frames(20, 1300);
  frames(15);
  frames(20, 2000);
  frames(21);
  frames(30, 1000);
  frames(30);
  assert.deepEqual(events.map(e => [e.reason, e.id]), [['pause', 1], ['pause', 2]]);
  assert.equal(events[0].pcm[0], 20);
  assert.equal(events[0].silenceMs, 420);
});

test('draft is replaced with a full phrase and stop flushes exactly once', () => {
  const {frames, phrases, events} = fixture();
  frames(86, 1200);
  frames(5, 1800);
  phrases.finish();
  phrases.finish();
  assert.deepEqual(events.map(e => [e.reason, e.id]), [['draft', 1], ['stop', 1]]);
  assert.equal(events[1].pcm.length, 91 * 320);
  assert.equal(events[1].pcm.at(-1), 1800);
});

test('long speech stays below the input limit without discarding the tail', () => {
  const {frames, events} = fixture();
  frames(525, 1000);
  frames(30);
  const parts = events.filter(item => item.reason !== 'draft');
  assert.deepEqual(parts.map(item => item.reason), ['split', 'pause']);
  assert.equal(parts[0].pcm.length, 9 * 16000);
  assert.equal(parts[1].pcm.length, (75 + 21) * 320);
});

test('queued finals keep their order and supersede stale previews', async () => {
  const shown = [], requests = [];
  const queue = new CaptionQueue(async item => { requests.push(item.reason); },
    item => shown.push(item.id), assert.fail);
  queue.add({id: 1, reason: 'draft'});
  queue.add({id: 1, reason: 'draft'});
  queue.add({id: 1, reason: 'pause'});
  queue.add({id: 2, reason: 'pause'});
  await queue.done;
  assert.deepEqual(requests, ['draft','pause','pause']);
  assert.deepEqual(shown, [1, 2]);
});

test('slow inference reports overload and retains already queued phrases', async () => {
  const seen = [];
  const queue = new CaptionQueue(async () => ({}), item => seen.push(item.id), assert.fail);
  for (let id = 1; id <= 5; id++) queue.add({id, reason: 'pause'});
  assert.throws(() => queue.add({id: 6, reason: 'pause'}), /backlog/);
  await queue.done;
  assert.deepEqual(seen, [1, 2, 3, 4, 5]);
});
