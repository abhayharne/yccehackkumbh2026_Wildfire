import assert from 'node:assert/strict';
import test from 'node:test';
import {gloss, toWire, fromWire} from '../web/src/gloss.js';
import {motions, playbackMode, sample} from '../web/src/avatar/motions.js';
import {elbow} from '../web/src/avatar/rig.js';
import {Vector3} from '../web/src/avatar/three.module.min.js';

const message = text => ({sentences:fromWire(toWire(gloss(text)).s)});

test('preview phrases survive the call protocol with a complete 3D sequence', () => {
  for (const [text, labels] of [
    ['Do you have a headache?', ['HEAD','PAIN']],
    ['Do you have a fever?', ['YOU','FEVER']],
    ['Hello', ['HELLO']],
  ]) {
    const item = message(text);
    assert.deepEqual(item.sentences[0].glosses,labels);
    assert.equal(playbackMode(item,null,true),'demo');
    assert.equal(playbackMode(item,null,false),'text');
  }
});

test('incomplete, negated and unsafe messages never animate a fragment', () => {
  for (const text of ['Hello. Do you have chest pain?', 'No fever', 'Do not take 0.5 mg', 'Hello xyz']) {
    assert.equal(playbackMode(message(text),null,true),'text');
  }
  const item = message('Fever');
  item.sentences[0].negated = true;
  assert.equal(playbackMode(item,null,true),'text');
  assert.equal(playbackMode({...message('Hello'),unknown:['word']},null,true),'text');
});

test('complete recordings take precedence and work without WebGL', () => {
  const library = {clips:new Map([['HEAD',true]])};
  const item = message('Headache');
  assert.equal(playbackMode(item,library,false),'text');
  assert.equal(playbackMode(item,library,true),'demo');
  library.clips.set('PAIN',true);
  assert.equal(playbackMode(item,library,false),'recorded');
  assert.equal(playbackMode(item,library,true),'recorded');
});

test('wrist paths return to neutral and stay within arm reach throughout', () => {
  const shoulder = new Vector3(-.805,-.068,0);
  const [rest] = sample(null,0);
  for (const [label,keys] of motions) {
    assert.deepEqual(keys[0],[0,rest]);
    assert.deepEqual(keys.at(-1),[1,rest]);
    let previous;
    for (let i=0; i<=100; i++) {
      const [a,b,t] = sample(label,i/100);
      const wrist = new Vector3(...a[0]).lerp(new Vector3(...b[0]),t);
      const joint = elbow(shoulder,wrist,-1);
      for (const end of [wrist,shoulder]) {
        assert.ok(Math.abs(joint.distanceTo(end)-1.04) < .001,label+' arm length');
      }
      if (previous) assert.ok(joint.distanceTo(previous)<.25,label+' elbow jump at '+i);
      previous = joint;
    }
  }
});
