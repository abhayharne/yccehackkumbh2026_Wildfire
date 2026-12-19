// Doctor side (Steps 8-9): live speech -> captions + ISL gloss for the patient, a typed fallback,
// and text-to-speech for the patient's confirmed sentences.
// Local Whisper uses the call's microphone. Online browser speech requires
// explicit selection and is never an automatic fallback.
import {callSpeech} from './speech-client.mjs';
import {gloss, toWire} from './gloss.js';
import {renderChips} from './chips.js';
import {now} from './latency.js';

const $ = id => document.getElementById(id);
const ECHO_TAIL_MS = 800;     // ignore the microphone briefly after our own speech ends
const TYPED_BASE = 500000000;

export function setupVoice({send, getStream, localEngine = callSpeech}) {
  const mode = $('speechMode');
  let local = null, muted = false, finishing = false, listening = '';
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
    if (!final) {
      $('heard').textContent = 'Draft · ' + st.text;
      return;
    }
    st.signsSent = st.text;
    const result = gloss(st.text);
    if (st.captionOnly) result.fallback = 'Incomplete or split phrase. Check the full caption.';
    $('heard').textContent = 'Patient sees: ' + st.text;
    renderChips($('doctorChips'), result.fallback ? [] : result.sentences);
    const missing = result.unknown.length ? ' Unmatched words include ' + result.unknown.join(', ') + '.' : '';
    $('noSign').textContent = result.fallback ? 'Caption only. ' + result.fallback + missing : '';
    if (!send({type: 'signs', u: st.u, text: st.text, ...toWire(result), at: st.at, sentAt: now()})) {
      fail('Caption sent. Sign playback could not be sent.');
    }
  }

  function utterance(index) {
    if (!ids.has(index)) ids.set(index, {u: ++counter, text: '', at: 0, signsSent: '', typed: false});
    return ids.get(index);
  }

  function discardDrafts() {
    if (!ready) return;
    for (const st of ids.values()) {
      if (st.text && !st.signsSent) {
        publish({...st, text: 'Caption incomplete. Please repeat.', at: now(), captionOnly: true}, true);
      }
    }
  }

  async function openLocal() {
    listening = 'Connecting to local Whisper…';
    sync();
    let engine;
    try {
      engine = local = localEngine({
        stream: getStream(), language: mode.value,
        blocked: () => speaking || Date.now() < muteUntil,
        onResult(item, result) {
          if (engine !== local || !ready || muted) return;
          const final = item.reason !== 'draft';
          const text = result.text.trim();
          if (!text && (!final || !ids.has(item.id))) return;
          const st = utterance(item.id);
          st.at = item.at;
          st.text = text || 'Caption incomplete. Please repeat.';
          st.captionOnly = item.captionOnly || !text;
          publish(st, final);
          if (final) ids.delete(item.id);
          if (!finishing) {
            listening = 'Local Whisper listening · ' + result.server_ms + ' ms server time';
            sync();
          }
        },
        onError(error) {
          if (engine !== local) return;
          stop();
          fail('Local captions stopped. ' + error.message + ' Type instead or restart captions.');
        },
      });
      await engine.start();
      if (local !== engine || finishing) return;
      listening = 'Local Whisper listening';
      sync();
    } catch {
      if (engine && engine !== local) return;
      stop();
      fail('Local Whisper unavailable. Run Start.cmd --call on this laptop or type instead.');
    }
  }

  function open() {
    const rec = recognition = new Recognition();
    rec.lang = 'en-IN';
    rec.continuous = true;
    rec.interimResults = true;
    ids = new Map();
    rec.onresult = e => {
      if (rec !== recognition || !wanted || muted || speaking || Date.now() < muteUntil) return;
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
      stop();
      fail(e.error === 'not-allowed' || e.error === 'service-not-allowed' ?
        'Microphone or speech service blocked. Allow the microphone, or type instead.' :
        e.error === 'network' ? 'Speech service unreachable. Chrome needs internet for live captions. Type instead.' :
        'Speech recognition stopped (' + e.error + '). Type instead.');
    };
    rec.onend = () => {
      if (rec !== recognition) return;
      // Chrome ends continuous sessions after silence. Restart unless that is looping.
      restarts = restarts.filter(t => Date.now() - t < 5000);
      if (wanted && restarts.length < 5) { restarts.push(Date.now()); setTimeout(() => wanted && recognition === rec && open(), 250); }
      else if (wanted) { wanted = false; fail('Speech recognition keeps stopping. Type instead.'); }
      sync();
    };
    rec.start();
  }

  function sync() {
    const online = mode.value === 'browser';
    mode.disabled = wanted;
    $('talk').disabled = !ready || muted || finishing || (online && !Recognition);
    $('talk').textContent = finishing ? 'Finishing…' : wanted ? 'Stop captions' : 'Start captions';
    $('talk').setAttribute('aria-pressed', String(wanted));
    $('voiceState').textContent = problem || (muted ? 'Microphone muted' :
      wanted ? listening : 'Captions off');
    $('voiceHelp').textContent = online ?
      'Online speech may send microphone audio to your browser provider.' :
      'Whisper processes speech on this laptop. The patient receives English captions. Only supported final wording triggers sign playback.';
  }

  function stop() {
    wanted = finishing = false;
    const rec = recognition;
    recognition = null;
    try { rec?.abort(); } catch { /* already stopped */ }
    local?.cancel();
    local = null;
    discardDrafts();
    ids.clear();
    sync();
  }

  mode.onchange = () => { problem = ''; sync(); };
  $('talk').onclick = async () => {
    if (wanted) {
      if (local) {
        finishing = true;
        listening = 'Finishing the last phrase…';
        sync();
        const engine = local;
        await engine.finish();
        if (engine !== local) return;
      }
      return stop();
    }
    if (!ready || muted) return;
    wanted = true;
    restarts = [];
    problem = '';
    if (mode.value !== 'browser') return openLocal();
    listening = 'Online browser speech listening';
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
    $('typed').disabled = $('typedSend').disabled = !ready;
    sync();
  }
  applyReady();

  return {
    setReady(value) {
      if (ready === value) return;
      ready = value;
      if (!ready) stop();
      else muted = getStream?.()?.getAudioTracks()[0]?.enabled === false;
      applyReady();
    },
    setMuted(value) {
      muted = value;
      if (muted) stop();
      sync();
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
      muted = getStream?.()?.getAudioTracks()[0]?.enabled === false;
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
