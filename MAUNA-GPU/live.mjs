import {CaptionQueue, Phrases} from './phrases.mjs';

const get = id => document.getElementById(id);
const mode = get('mode'), record = get('record'), status = get('state');
let session = null;
let cleared = 0;

function display(text, kind, detail = '') {
  get('kind').textContent = kind;
  get('caption').classList.toggle('draft', kind === 'DRAFT');
  get('caption').textContent = text;
  get('timing').textContent = detail;
}

get('clear').onclick = () => {
  cleared++;
  session?.phrases.reset();
  get('history').replaceChildren();
  display('Your words will appear here.', 'ENGLISH');
};

function show(item, result) {
  if (item.epoch !== cleared) return;
  if (item.reason === 'draft') {
    if (result.text) display(result.text, 'DRAFT');
    return;
  }
  if (!result.text) {
    display('No speech recognized. Please repeat.', 'ENGLISH');
    return;
  }
  const elapsed = Math.round(performance.now() - item.sent + item.silenceMs);
  const split = item.reason === 'split';
  const label = split ? 'CONTINUING' : 'CAPTION';
  const timing = item.reason === 'pause' ? 'Last voice to reply ≈ ' + elapsed + ' ms · ' : '';
  display(result.text, label, timing + 'Server ' + result.server_ms + ' ms · Audio ' + result.audio_s + ' s');
  const row = document.createElement('li');
  row.textContent = result.text + (split ? ' …' : '');
  const history = get('history');
  history.prepend(row);
  if (history.children.length > 12) history.lastChild.remove();
}

async function request(item) {
  const response = await fetch('/' + item.language, {
    method: 'POST', body: item.pcm, signal: AbortSignal.timeout(20000),
    headers: {'Content-Type': 'audio/x-mauna-pcm', 'X-Mauna': '1',
              'X-Mauna-Draft': item.reason === 'draft' ? '1' : '0'},
  });
  const result = await response.json();
  if (!response.ok) throw Error(result.error || 'Caption request failed.');
  return result;
}

function release(s) {
  if (s.worklet) s.worklet.port.onmessage = null;
  s.stream?.getTracks().forEach(track => track.stop());
  s.context?.close().catch(() => {});
}

async function stop(s, message = '') {
  if (session !== s || s.stopping) return;
  s.stopping = true;
  record.disabled = true;
  record.setAttribute('aria-pressed', 'false');
  status.dataset.live = 'false';
  status.textContent = 'Microphone off · Finishing captions';
  release(s);
  try {
    if (!message) s.phrases.finish();
  } catch (error) {
    message = error.message;
  }
  if (message) get('warning').textContent = message;
  await s.queue.done;
  if (get('caption').classList.contains('draft')) display('Incomplete phrase. Please repeat.', 'ENGLISH');
  session = null;
  mode.disabled = record.disabled = false;
  record.className = '';
  record.textContent = 'Start listening';
  status.textContent = 'Microphone off';
}

async function start() {
  const s = session = {};
  const language = mode.value;
  record.disabled = mode.disabled = true;
  get('warning').textContent = '';
  status.textContent = 'Requesting microphone access';
  s.queue = new CaptionQueue(request, show, error => {
    get('warning').textContent = 'A phrase could not be captioned. ' + error.message;
    if (!s.stopping) stop(s, get('warning').textContent);
  });
  s.phrases = new Phrases(item => s.queue.add({...item, language, sent: performance.now(), epoch: cleared}));
  try {
    s.context = new AudioContext({sampleRate: 16000});
    await s.context.resume();
    await s.context.audioWorklet.addModule('/capture.mjs');
    s.stream = await navigator.mediaDevices.getUserMedia({
      audio: {channelCount: 1, noiseSuppression: true, echoCancellation: true, autoGainControl: true},
    });
    if (s.stopping) return release(s);
    s.stream.getAudioTracks()[0].onended = () => stop(s, 'Microphone disconnected.');
    s.worklet = new AudioWorkletNode(s.context, 'mauna-capture', {
      channelCount: 1, channelCountMode: 'explicit', outputChannelCount: [1],
    });
    s.worklet.onprocessorerror = () => stop(s, 'Audio capture failed. Restart listening.');
    s.worklet.port.onmessage = ({data}) => {
      try {
        s.phrases.push(data);
        const next = s.phrases.active ? 'Hearing speech' : s.queue.busy ? 'Listening · Processing' : 'Listening';
        if (status.textContent !== next) status.textContent = next;
      } catch (error) { stop(s, error.message); }
    };
    s.source = s.context.createMediaStreamSource(s.stream);
    s.source.connect(s.worklet).connect(s.context.destination);
    status.textContent = 'Listening';
    status.dataset.live = 'true';
    record.className = 'live';
    record.setAttribute('aria-pressed', 'true');
    record.textContent = 'Stop listening';
    record.disabled = false;
  } catch (error) {
    stop(s, 'Check microphone access in Chrome or Edge. ' + error.message);
  }
}

record.onclick = () => session ? stop(session) : start();
window.addEventListener('pagehide', () => {
  if (session) stop(session, 'Listening ended when you left this page.');
});
