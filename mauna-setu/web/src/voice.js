// Doctor side (Steps 8-9): live speech -> captions + ISL gloss for the patient, a typed fallback,
// and text-to-speech for the patient's confirmed sentences.
// Chrome's Web Speech API sends microphone audio to Google's speech service. Use fictional content
// in demos, or switch to a local Faster-Whisper receiver for private use.
import {gloss, toWire} from './gloss.js';
import {renderChips} from './chips.js';
import {now} from './latency.js';

const $ = id => document.getElementById(id);
const ECHO_TAIL_MS = 800;     // ignore the microphone briefly after our own speech ends
const TYPED_BASE = 500000000;

export function setupVoice({send}) {
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  let recognition = null, wanted = false, ready = false, counter = 0, typedCount = 0;
  let ids = new Map(), speaking = false, muteUntil = 0, restarts = [], problem = '';

  const fail = text => { problem = text; $('voiceState').textContent = text; };

  function publish(st, final) {
    if (!st.text || st.signsSent === st.text) return;
    if (st.text.length > 500) {
      if (final) fail('Caption too long to send. Please repeat in shorter phrases.');
      return;
    }
    // Interim hypotheses are useful as captions, but a pause can precede a
    // correction, a negative or a condition. Only commit a final transcript.
    const sent = send({type: 'caption', u: st.u, text: st.text, final, typed: st.typed, at: st.at, sentAt: now()});
    if (!sent) return fail('Could not send the caption. Check the call connection.');
    if (!final) return;
    st.signsSent = st.text;
    const result = gloss(st.text);
    $('heard').textContent = 'Patient sees: ' + st.text;
    renderChips($('doctorChips'), result.fallback ? [] : result.sentences);
    const missing = result.unknown.length ? ' Unmatched words include ' + result.unknown.join(', ') + '.' : '';
    $('noSign').textContent = result.fallback ? 'Caption only. ' + result.fallback + missing : '';
    send({type: 'signs', u: st.u, text: st.text, ...toWire(result), at: st.at, sentAt: now()});
  }

  function utterance(index) {
    if (!ids.has(index)) ids.set(index, {u: ++counter, text: '', at: 0, signsSent: '', typed: false});
    return ids.get(index);
  }

  function open() {
    const rec = recognition = new Recognition();
    rec.lang = 'en-IN';
    rec.continuous = true;
    rec.interimResults = true;
    ids = new Map();
    rec.onresult = e => {
      if (rec !== recognition || speaking || Date.now() < muteUntil) return;
      const t = now();
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const text = e.results[i][0].transcript.trim();
        if (!text) continue;
        const st = utterance(i);
        if (text !== st.text) { st.text = text; st.at = t; }
        publish(st, e.results[i].isFinal);
      }
    };
    rec.onerror = e => {
      if (rec !== recognition || e.error === 'no-speech' || e.error === 'aborted') return;
      wanted = false;
      fail(e.error === 'not-allowed' || e.error === 'service-not-allowed' ?
        'Microphone or speech service blocked. Allow the microphone, or type instead.' :
        e.error === 'network' ? 'Speech service unreachable. Chrome needs internet for live captions. Type instead.' :
        'Speech recognition stopped (' + e.error + '). Type instead.');
    };
    rec.onend = () => {
      if (rec !== recognition) return;
      // Chrome ends continuous sessions after silence. Restart unless that is looping.
      restarts = restarts.filter(t => Date.now() - t < 5000);
      if (wanted && restarts.length < 5) { restarts.push(Date.now()); setTimeout(() => wanted && open(), 250); }
      else if (wanted) { wanted = false; fail('Speech recognition keeps stopping. Type instead.'); }
      sync();
    };
    rec.start();
  }

  function sync() {
    $('talk').textContent = wanted ? 'Stop speaking' : 'Start speaking';
    $('talk').setAttribute('aria-pressed', String(wanted));
    $('voiceState').textContent = problem || (wanted ? 'Listening…' : 'Microphone captions off');
  }

  function stop() {
    wanted = false;
    const rec = recognition;
    recognition = null;
    try { rec?.abort(); } catch { /* already stopped */ }
    ids = new Map();
    sync();
  }

  $('talk').onclick = () => {
    if (wanted) return stop();
    if (!Recognition) return fail('This browser has no speech recognition. Use Chrome, or type instead.');
    wanted = true;
    restarts = [];
    problem = '';
    try { open(); sync(); } catch { stop(); fail('Could not start the microphone. Type instead.'); }
  };

  $('typedForm').onsubmit = e => {
    e.preventDefault();
    const text = $('typed').value.trim();
    if (!text || !ready) return;
    const st = {u: TYPED_BASE + ++typedCount, text, at: now(), signsSent: '', typed: true};
    publish(st, true);
    $('typed').value = '';
  };

  function applyReady() {
    $('talk').disabled = !ready || !Recognition;
    $('typed').disabled = $('typedSend').disabled = !ready;
    $('voiceHelp').textContent = !Recognition ? 'Speech recognition is not available here. Use Chrome, or type.' :
      ready ? 'Captions appear live. Sign playback waits for final wording. Some messages use captions only.' :
      'Available once the patient has joined.';
  }
  applyReady();

  return {
    setReady(value) {
      if (ready === value) return;
      ready = value;
      if (!ready) stop();
      applyReady();
    },
    stop,
    // Read a confirmed patient sentence aloud. The microphone is ignored meanwhile to avoid echo.
    speak(text, onStart) {
      if (!$('readAloud').checked || !('speechSynthesis' in window)) return false;
      try {
        const say = new SpeechSynthesisUtterance(text);
        say.lang = 'en-IN';
        say.onstart = () => { speaking = true; onStart?.(now()); };
        const done = () => { speaking = false; muteUntil = Date.now() + ECHO_TAIL_MS; };
        say.onend = say.onerror = done;
        window.speechSynthesis.speak(say);
        return true;
      } catch { return false; }
    },
    cancelSpeech() { window.speechSynthesis?.cancel(); speaking = false; },
    reset() {
      stop();
      $('heard').textContent = '';
      $('doctorChips').replaceChildren();
      $('noSign').textContent = '';
      $('typed').value = '';
      problem = '';
      sync();
    },
  };
}
