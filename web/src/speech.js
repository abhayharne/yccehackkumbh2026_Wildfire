// Doctor speech -> English text, using local Whisper on this laptop (/transcribe).
// Click once to start, again to stop. The text lands in the message box for the doctor to check and send.
const CHUNK = 32000, LIMIT_MS = 60000, RATE = 16000;
const NAMES = {en: 'English', hi: 'Hindi', mr: 'Marathi', gu: 'Gujarati', bn: 'Bengali', ta: 'Tamil', te: 'Telugu',
  kn: 'Kannada', ml: 'Malayalam', pa: 'Punjabi', ur: 'Urdu'};

// Decode the recording and resample to 16 kHz mono 16-bit PCM, the input Whisper expects.
async function pcm16(blob) {
  const ctx = new AudioContext();
  try {
    const decoded = await ctx.decodeAudioData(await blob.arrayBuffer());
    const offline = new OfflineAudioContext(1, Math.ceil(decoded.duration * RATE), RATE);
    const src = offline.createBufferSource();
    src.buffer = decoded;
    src.connect(offline.destination);
    src.start();
    const samples = (await offline.startRendering()).getChannelData(0);
    const out = new Int16Array(samples.length);
    for (let i = 0; i < samples.length; i++) out[i] = Math.max(-1, Math.min(1, samples[i])) * 32767;
    return new Uint8Array(out.buffer);
  } finally {
    ctx.close();
  }
}

function socket() {
  return new Promise((resolve, reject) => {
    const ws = new WebSocket(`ws://${location.host}/transcribe`);
    ws.binaryType = 'arraybuffer';
    ws.onopen = () => resolve(ws);
    ws.onerror = () => reject(new Error('Speech service unreachable. Restart run.py.'));
  });
}

function next(ws) {
  return new Promise((resolve, reject) => {
    ws.onmessage = e => resolve(JSON.parse(e.data));
    ws.onclose = () => reject(new Error('Speech service closed the connection.'));
  });
}

/**
 * @param {{button:HTMLButtonElement, status:(text:string, busy?:boolean)=>void,
 *          stream:()=>MediaStream|null, done:(result:{text:string, language:string})=>void}} opts
 */
export function setupSpeech({button, status, stream, done}) {
  if (!window.MediaRecorder) { button.hidden = true; return; }
  let recorder = null, own = null, timer = 0, warmed = false;

  async function warm() {
    if (warmed) return;
    warmed = true;
    try {
      const ws = await socket();
      ws.send(JSON.stringify({type: 'warm'}));
      await next(ws);
      ws.close();
    } catch { warmed = false; }
  }

  async function start() {
    const live = stream()?.getAudioTracks().find(t => t.readyState === 'live');
    let media;
    if (live) media = new MediaStream([live.clone()]);
    else media = own = await navigator.mediaDevices.getUserMedia({audio: true});
    media.getAudioTracks().forEach(t => { t.enabled = true; });
    const chunks = [];
    const type = MediaRecorder.isTypeSupported('audio/webm;codecs=opus') ? 'audio/webm;codecs=opus' : '';
    recorder = new MediaRecorder(media, type ? {mimeType: type} : {});
    recorder.ondataavailable = e => { if (e.data.size) chunks.push(e.data); };
    recorder.onstop = () => {
      media.getTracks().forEach(t => t.stop());
      own = null;
      send(new Blob(chunks, {type: recorder?.mimeType || 'audio/webm'}));
      recorder = null;
    };
    recorder.start();
    button.setAttribute('aria-pressed', 'true');
    button.title = 'Stop and convert to text';
    status('Listening… click the mic again when you finish.', true);
    timer = setTimeout(stop, LIMIT_MS);
    warm();
  }

  function stop() {
    clearTimeout(timer);
    if (recorder?.state === 'recording') recorder.stop();
    button.setAttribute('aria-pressed', 'false');
    button.title = 'Speak your message';
  }

  async function send(blob) {
    button.disabled = true;
    status('Converting speech to English…', true);
    try {
      const bytes = await pcm16(blob);
      const ws = await socket();
      for (let i = 0; i < bytes.length; i += CHUNK) ws.send(bytes.slice(i, i + CHUNK));
      ws.send(JSON.stringify({type: 'end'}));
      const reply = await next(ws);
      ws.close();
      if (reply.type !== 'text') throw new Error(reply.message || 'Could not transcribe.');
      if (!reply.text) throw new Error('No words heard. Try again a little closer to the mic.');
      const lang = NAMES[reply.language] || reply.language;
      done({text: reply.text, language: lang});
      status(`Heard ${lang}${reply.language === 'en' ? '' : ' → English'} in ${reply.seconds}s. Check it, then send.`);
    } catch (err) {
      status(err.message || String(err));
    } finally {
      button.disabled = false;
    }
  }

  button.onclick = () => {
    if (recorder) return stop();
    start().catch(err => status(err.name === 'NotAllowedError' ? 'Microphone access denied.' : 'Microphone unavailable.'));
  };
}
