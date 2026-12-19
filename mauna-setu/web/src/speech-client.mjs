import {Phrases, CaptionQueue} from './phrases.mjs';

// Only the doctor laptop talks to its own loopback Whisper service.
const LOCAL = 'http://127.0.0.1:8765';

export async function requestCaption(item, base = '', signal) {
  const timeout = AbortSignal.timeout(20000);
  const response = await fetch(base + '/' + item.language, {
    method: 'POST', body: item.pcm,
    signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
    credentials: 'omit', redirect: 'error',
    headers: {'Content-Type': 'audio/x-mauna-pcm', 'X-Mauna': '1',
              'X-Mauna-Draft': item.reason === 'draft' ? '1' : '0'},
  });
  const result = await response.json();
  if (!response.ok || typeof result.text !== 'string') throw Error(result.error || 'Caption request failed.');
  return result;
}

export async function connectAudio(context, stream, frame, fail) {
  await context.resume();
  await context.audioWorklet.addModule(new URL('./capture.mjs', import.meta.url));
  const worklet = new AudioWorkletNode(context, 'mauna-capture', {
    channelCount: 1, channelCountMode: 'explicit', outputChannelCount: [1],
  });
  worklet.onprocessorerror = () => fail(Error('Audio capture failed. Restart listening.'));
  worklet.port.onmessage = ({data}) => {
    try { frame(data); } catch (error) { fail(error); }
  };
  const source = context.createMediaStreamSource(stream);
  source.connect(worklet).connect(context.destination);
  return {source, worklet};
}

// Borrow the existing WebRTC microphone track. Closing this graph must never
// stop the track, open a second microphone or change the outgoing call audio.
export function callSpeech({stream, language, blocked, onResult, onError}) {
  const track = stream?.getAudioTracks()[0];
  if (!track?.enabled || track.readyState !== 'live') throw Error('Unmute the call microphone first.');
  const controller = new AbortController();
  const {signal} = controller;
  const context = new AudioContext({sampleRate: 16000});
  let capture, closing = false, continuation = false;

  const fail = error => {
    if (!signal.aborted) onError(error);
  };
  const queue = new CaptionQueue(
    item => requestCaption(item, LOCAL, signal),
    (item, result) => {
      if (!signal.aborted && track.enabled) onResult(item, result);
    }, fail);
  const phrases = new Phrases(item => {
    // A forced split can lose a condition or negative. Neither side of
    // the split may trigger motion, even if each part maps to known labels.
    const split = item.reason === 'split' || item.reason === 'interrupted';
    const at = performance.timeOrigin + performance.now() - item.silenceMs;
    queue.add({...item, at, language, captionOnly: continuation || split || item.reason === 'stop'});
    if (item.reason !== 'draft') continuation = split;
  });

  function release() {
    closing = true;
    if (capture) capture.worklet.port.onmessage = null;
    if (context.state !== 'closed') context.close().catch(() => {});
  }

  return {
    async start() {
      await context.resume();
      const response = await fetch(LOCAL + '/ready', {
        signal: AbortSignal.any([signal, AbortSignal.timeout(4000)]),
        credentials: 'omit', redirect: 'error', cache: 'no-store',
      });
      if (!response.ok || !(await response.json()).ready) throw Error('Whisper is unavailable.');
      if (closing) return;
      capture = await connectAudio(context, stream, data => {
        if (closing) return;
        if (!track.enabled || blocked()) {
          // Finish any pending draft as text only, before ignoring read-aloud audio.
          if (phrases.active) phrases.finish('interrupted');
          else if (phrases.frames.length) phrases.reset();
          return;
        }
        phrases.push(data);
      }, fail);
    },
    async finish() {
      release();
      try { phrases.finish(); } catch (error) { fail(error); }
      await queue.done;
    },
    cancel() {
      controller.abort();
      queue.waiting.length = 0;
      release();
    },
  };
}
