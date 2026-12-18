import {setupTracking} from './tracking.js';
import {call} from './webrtc.js';
import {encode, parse} from './protocol.js';
import {Clock, Meter, now, renderMeter} from './latency.js';
import {setupCaptions} from './captions.js';
import {createAvatar} from './avatar.js';
import {setupVoice} from './voice.js';
import {fromWire, gloss} from './gloss.js';

const $ = id => document.getElementById(id);
const role = location.pathname === '/doctor' ? 'doctor' : 'patient';
const tracker = setupTracking(role, packet=>{
  // The send time is stamped as late as possible so the doctor can measure transport delay.
  if (packet.timing) packet.timing.sentAt = now();
  const bytes=encode(packet);
  if (!session?.send(bytes)) return false;
  showApproved(packet,true);
  return true;
});
const other = role === 'doctor' ? 'patient' : 'doctor';
const name = word => word[0].toUpperCase() + word.slice(1);
const room = new URLSearchParams(location.search).get('room') ?? 'demo';
const valid = /^[a-zA-Z0-9_-]{1,48}$/.test(room);
let stream, session, attempt = 0;

document.title = name(role) + ' · MAUNA Setu';
$('title').textContent = name(role) + ' view';
$('room').textContent = valid ? room : 'Invalid';
$('other').textContent = name(other);
$('counterpart').href = '/' + other + '?room=' + encodeURIComponent(valid ? room : 'demo');
$('counterpart').textContent = 'Open ' + other + ' view ↗';
$('join').disabled = !valid;
if (!valid) $('error').textContent = 'Room names need 1–48 letters, numbers, underscores or hyphens.';

// ---- Step 10: clock sync and latency meter (both screens show both directions) ----
const meter = new Meter();
meter.onChange = () => renderMeter(meter, $('latRows'));
renderMeter(meter, $('latRows'));
const clock = new Clock({send: text => session?.sendPing(text) ?? false});
let clockOn = false;
function clockInfo() {
  $('clockInfo').textContent = clock.ready ?
    `Clock offset ${Math.round(clock.offset)} ms · round trip ${Math.round(clock.rtt)} ms` :
    'Clock not synchronised yet. Latency is only recorded once it is.';
}
// A cross-machine delay is meaningless until both clocks are aligned, so nothing is recorded before that.
// A hidden tab pauses animation frames, which would inflate "painted" times, so it records nothing.
function measure(kind, ms, note = '') {
  if (document.hidden || !clock.ready || !meter.record(kind, ms, 'local', note)) return;
  session?.sendPing(JSON.stringify({k: 'lat', m: kind, v: Math.round(ms * 10) / 10}));
}
function onPing(text) {
  const report = clock.receive(text);
  if (report) meter.record(report.kind, report.ms, 'reported');
  clockInfo();
}
$('latCsv').onclick = () => {
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([meter.csv()], {type: 'text/csv'}));
  link.download = `mauna-latency-${role}.csv`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
};
clockInfo();

// ---- Step 8/9: role-specific panels ----
const seen = new Set();
const once = key => !seen.has(key) && (seen.add(key), seen.size > 400 && seen.delete(seen.values().next().value), true);
$('captionDock').hidden = $('patientReturn').hidden = role !== 'patient';
$('doctorVoice').hidden = role !== 'doctor';
const captions = role === 'patient' ? setupCaptions({onPainted(p, t) {
  if (once('cap' + p.at)) measure('d2p_caption', t - (p.at - clock.offset), p.typed ? 'typed' : 'speech');
}}) : null;
const avatar = role === 'patient' ? createAvatar({
  canvas: $('avatar'), figure: $('figure'), chipBox: $('signChips'), note: $('avatarNote'),
  badge: $('motionType'), label: $('motionLabel'),
  onAvailability(available) { $('previewTools').hidden = Boolean(session) || !available; },
  onIdle() { $('replay').disabled = !avatar.canReplay(); },
}) : null;
if (avatar) {
  $('avatarBox').hidden = false;
  avatar.load();
  $('previewMotion').onclick = () => {
    if (!session) avatar.preview(gloss($('previewPhrase').value));
  };
  avatar.stop();
  $('replay').onclick = () => avatar.replay();
  $('avatarSpeed').onchange = e => avatar.setRate(Number(e.target.value));
}
const voice = role === 'doctor' ? setupVoice({getStream: () => stream, send: packet => session?.send(encode(packet)) ?? false}) : null;

function onPacket(data) {
  const packet = parse(role, data);
  if (!packet) return;
  if (packet.type === 'approved') return doctorReceives(packet);
  if (packet.type === 'caption') return captions.receive(packet);
  // Empty sequences and older senders' unknown words must not leave a
  // previous instruction playing or replayable beside a new caption.
  $('replay').disabled = !packet.s.length || packet.unk.length > 0;
  if ($('replay').disabled) return avatar.captionOnly(packet.text);
  avatar.enqueue({u: packet.u, sentences: fromWire(packet.s), unknown: packet.unk,
    onStart(t, immediate) {
      // Only a sentence that started straight away says anything about processing delay.
      if (immediate && once('sig' + packet.at)) measure('d2p_signs', t - (packet.at - clock.offset));
    }});
}

function doctorReceives(packet) {
  showApproved(packet);
  const sent = packet.timing ? packet.timing.sentAt - clock.offset : null;
  const finish = (kind, t) => {
    if (sent === null || !clock.ready) return;
    measure(kind, packet.timing.recognizerMs + (t - sent));
  };
  voice.speak(packet.text, t => finish('p2d_tts', t));
  if (sent === null) return;
  requestAnimationFrame(() => {
    const t = now();
    measure('p2d_transport', t - sent);
    measure('p2d_recognizer', packet.timing.recognizerMs);
    measure('p2d_review', packet.timing.reviewMs, 'human');
    finish('p2d_machine', t);
  });
}

function status(value) {
  if (value.includes('left')) {
    clearChat();
    captions?.reset();
    avatar?.stop();
    voice?.cancelSpeech();
    voice?.reset();
  }
  $('status').textContent = value;
  document.body.dataset.state = value;
  $('headline').textContent = value === 'Ready' ? 'Ready to connect?' :
    value.includes('Waiting') ? 'Waiting for the ' + other : value;
  $('hint').textContent = value === 'Ready' ? 'Join to turn on your camera and microphone.' :
    value.includes('Waiting') ? 'Keep this tab open while they join the same room.' :
    value === 'Connected' ? 'The remote video is starting.' : 'Setting up your call…';
}

function showChannels(links) {
  for (const key of ['kp','msg','ping']) {
    const open = links[key]?.readyState === 'open';
    $(key).classList.toggle('open', open);
    $(key).title = key + (open ? ' open' : ' closed');
  }
  tracker.setChannel(links.kp);
  tracker.setPeer(links.msg);

  const online = links.msg?.readyState === 'open';
  const pinging = links.ping?.readyState === 'open';
  if (pinging && !clockOn) { clockOn = true; clock.start(); }
  else if (!pinging && clockOn) { clockOn = false; clock.reset(); clockInfo(); }
  voice?.setReady(online);
  $('text').disabled = $('send').disabled = !online;
  $('chatHint').textContent = online ? 'Send a message to the ' + other + '.' : 'Chat opens when both people join.';
}

function remote(media) {
  if ($('remote').srcObject === media) return;
  $('remote').srcObject = media;
  $('resume').hidden = true;
  if (media) $('remote').play().catch(() => {
    if ($('remote').srcObject === media) $('resume').hidden = false;
  });
}
$('resume').onclick = async () => { await $('remote').play(); $('resume').hidden = true; };

function showApproved(packet,mine=false) {
  const signs = packet.words?.map(w => w.gloss + (w.picked ? ' (chosen)' : ' ' + w.score + '%')).join(' · ') ?? '';
  bubble(packet.text,mine,packet.practice?'Practice example':'Patient confirmed',signs ? 'Signs: ' + signs : '');
  if (!mine) {
    const areas={HEAD:[32,6],EYE:[32,13],EAR:[42,13],THROAT:[32,24],CHEST:[32,37],
      STOMACH:[32,51],BACK:[32,44],LEG:[40,82],HAND:[6,56],TOOTH:[32,18]};
    const point=Object.hasOwn(areas,packet.location) && areas[packet.location];
    $('painLocation').hidden=!point;
    $('painText').textContent='';
    if (point) {
      $('painText').textContent=(packet.practice?'Practice / ':'')+'Pain location / '+packet.location;
      $('painDot').setAttribute('cx',point[0]);
      $('painDot').setAttribute('cy',point[1]);
    }
  }
}

function bubble(text, mine = false, label='', detail='') {
  $('empty').hidden = true;
  const div = document.createElement('div');
  div.className = mine ? 'bubble mine' : 'bubble';
  const by = document.createElement('strong');
  by.textContent = label || (mine ? 'You' : name(other));
  div.append(by, document.createTextNode(text));
  if (detail) {
    const small = document.createElement('small');
    small.textContent = detail;
    div.append(small);
  }
  $('log').append(div);
  div.scrollIntoView({block:'nearest'});
}
$('composer').onsubmit = e => {
  e.preventDefault();
  const text = $('text').value.trim();
  if (text && session?.send(text)) {
    bubble(text, true);
    $('text').value = '';
  }
};

function clearChat() {
  $('painLocation').hidden=true;
  $('painText').textContent='';
  $('log').replaceChildren();
  $('empty').hidden = false;
  $('text').value = '';
}

function leave(reason = '') {
  attempt++;
  tracker.stop();
  voice?.cancelSpeech();
  voice?.reset();
  captions?.reset();
  avatar?.stop();
  seen.clear();
  $('tracking').disabled=true;
  paused=false;
  pauseLabel();
  session?.close();
  session = null;
  if (avatar) $('previewTools').hidden = !avatar.has3D();
  stream?.getTracks().forEach(track => track.stop());
  stream = $('local').srcObject = null;
  $('join').disabled = !valid;
  $('join').hidden = false;
  $('controls').hidden = true;
  clearChat();
  $('error').textContent = reason;
  status('Ready');
}

function toggle(kind, button) {
  const track = stream.getTracks().find(t => t.kind === kind);
  track.enabled = !track.enabled;
  button.setAttribute('aria-pressed', String(!track.enabled));
  button.lastElementChild.textContent = kind === 'audio' ?
    (track.enabled ? 'Mute' : 'Unmute') : (track.enabled ? 'Stop video' : 'Start video');
}

$('mic').onclick = () => {
  toggle('audio', $('mic'));
  voice?.setMuted(!stream.getAudioTracks()[0].enabled);
};
let paused=false;
function pauseLabel() {
  $('pauseVideo').textContent=paused?'Resume video sharing':'Skeleton only';
  $('pauseVideo').setAttribute('aria-pressed',String(paused));
}
$('pauseVideo').onclick=async()=>{
  const current=session;
  $('pauseVideo').disabled=true;
  try {
    await current.pauseVideo(!paused);
    if (session!==current) return;
    paused=!paused;
    pauseLabel();
  } catch {
    if (session===current) $('error').textContent='Could not change video sharing. Try again once connected.';
  } finally {
    tracker.updateButton();
  }
};
$('cam').onclick = () => {
  toggle('video', $('cam'));
  const off = !stream.getVideoTracks()[0].enabled;
  if (off) tracker.stop();
  $('tracking').disabled=off;
};
$('leave').onclick = () => leave();
window.addEventListener('pagehide', () => leave());
$('join').onclick = async () => {
  if (!navigator.mediaDevices?.getUserMedia) return leave('Open this page on localhost for camera access.');
  const ticket = ++attempt;
  $('error').textContent = '';
  $('join').disabled = true;
  status('Allow camera and mic');
  try {
    const media = await navigator.mediaDevices.getUserMedia({
      video:{width:{ideal:960},height:{ideal:540},frameRate:{ideal:30}}, audio:true
    });
    if (ticket !== attempt) return media.getTracks().forEach(track => track.stop());
    stream = $('local').srcObject = media;
    for (const track of stream.getTracks()) track.onended = () => leave('A media device disconnected. Please rejoin.');
    $('join').hidden = true;
    $('controls').hidden = false;
    $('tracking').disabled = false;
    for (const id of ['mic','cam']) $(id).setAttribute('aria-pressed','false');
    $('mic').lastElementChild.textContent = 'Mute';
    $('cam').lastElementChild.textContent = 'Stop video';
    status('Connecting');
    if (avatar) {
      $('previewTools').hidden = true;
      avatar.stop();
    }
    session = call({room, role, stream, status, remote, message:text=>bubble(text), structured:onPacket, ping:onPing, channels:showChannels, fail:leave});
  } catch (err) {
    if (ticket === attempt) leave(err.name === 'NotAllowedError' ?
      'Camera or microphone access denied. Allow both in site settings and retry.' :
      'Camera or microphone unavailable. Check both devices and close other camera apps.');
  }
};
status('Ready');
showChannels({});
