import {setupTracking} from './tracking.js';
import {call} from './webrtc.js';
import {setupSpeech} from './speech.js';

const $ = id => document.getElementById(id);
const role = location.pathname === '/doctor' ? 'doctor' : 'patient';
const wordMode = document.body.dataset.words==='true';
const viewer = wordMode && role==='doctor';
if (wordMode) {
  document.body.dataset.role=role;
  document.querySelector('.tag').textContent=document.body.dataset.phrases?'Clinical phrase test':'Single-word test';
  $('mic').hidden=true;
  if (viewer) {
    $('join').textContent='Join as viewer';
    $('cam').hidden=true;
    $('remote').muted=true;
  }
}
const tracker = setupTracking(role, packet=>{
  const bytes=new TextEncoder().encode(JSON.stringify(packet));
  if (!session?.send(bytes)) return false;
  showApproved(packet,true);
  return true;
});
const other = role === 'doctor' ? 'patient' : 'doctor';
const name = word => word[0].toUpperCase() + word.slice(1);
const room = new URLSearchParams(location.search).get('room') ?? 'demo';
const valid = /^[a-zA-Z0-9_-]{1,48}$/.test(room);
let stream, session, attempt = 0;

// 3D sign avatar: the patient sees doctor messages signed; the doctor sees a preview of what was signed.
let signer = null, greeted = false;
if (!wordMode) {
  $('signer').hidden = false;
  import('./avatar/panel.js').then(({mountSigner}) => mountSigner($('signer'), role === 'patient' ?
    {intro: 'Messages from the doctor are signed here in Indian Sign Language. Words without a recorded sign appear as text.'} :
    {title: 'Patient sees these signs', intro: 'Each message you send is signed for the patient. Grey words have no recorded sign yet.'}))
    .then(a => { signer = a; }).catch(() => { $('signer').hidden = true; });
}
// Patient: the avatar is the main view, so it sits above the call.
if (!wordMode && role === 'patient') document.querySelector('.grid').before($('signer'));

// Doctor: speak -> English (local Whisper) -> ISL gloss preview -> send -> patient's avatar signs it.
function islPreview() {
  const text = $('text').value.trim();
  const list = text && signer ? signer.gloss(text) : [];
  $('islLine').textContent = list.length ? 'ISL order: ' + list.map(t => t.gloss || `(${t.word})`).join(' · ') : '';
  $('speechInfo').hidden = !$('islLine').textContent && !$('speechStatus').textContent;
}
if (!wordMode && role === 'doctor') {
  $('speak').hidden = false;
  $('autoSendRow').hidden = false;
  $('text').addEventListener('input', islPreview);
  setupSpeech({
    button: $('speak'),
    stream: () => stream,
    status: (text, busy = false) => {
      $('speechStatus').textContent = text;
      $('speechInfo').classList.toggle('busy', busy);
      islPreview();
    },
    done: ({text}) => {
      $('text').value = text;
      islPreview();
      // Speech -> English -> ISL order -> avatar, without another click when the call is connected.
      if ($('autoSend').checked && !$('send').disabled) $('composer').requestSubmit();
      else $('text').focus();
    },
  });
}

// Subtitles over the other person's video: the doctor reads the English from the patient's confirmed
// signs, the patient reads what the doctor said while the avatar signs it.
let captionTimer = 0;
function caption(who, text, note = '') {
  clearTimeout(captionTimer);
  $('captionWho').textContent = who + (note ? ' · ' + note : '');
  $('captionText').textContent = text;
  $('caption').hidden = false;
  $('caption').classList.remove('fade');
  $('caption').classList.toggle('big', role === 'doctor');
  if (role === 'doctor') return;   // The doctor's caption stays until the patient's next sentence
  const words = text.split(/\s+/).length;
  captionTimer = setTimeout(() => {
    $('caption').classList.add('fade');
    captionTimer = setTimeout(() => { $('caption').hidden = true; }, 600);
  }, Math.max(7000, 4000 + words * 450));
}
function hideCaption() {
  clearTimeout(captionTimer);
  $('caption').hidden = true;
}

function incoming(text) {
  bubble(text);
  caption(name(other), text, role === 'patient' ? 'signed by the avatar' : '');
  if (role === 'patient') signer?.say(text);
}

document.title = name(role) + ' · MAUNA Setu';
$('title').textContent = name(role) + ' view';
$('room').textContent = valid ? room : 'Invalid';
$('other').textContent = name(other);
$('counterpart').href = '/' + other + '?room=' + encodeURIComponent(valid ? room : 'demo');
$('counterpart').textContent = 'Open ' + other + ' view ↗';
$('join').disabled = !valid;
if (!valid) $('error').textContent = 'Room names need 1–48 letters, numbers, underscores or hyphens.';

function status(value) {
  if (value.includes('left')) clearChat();
  $('status').textContent = value;
  document.body.dataset.state = value;
  $('headline').textContent = value === 'Ready' ? 'Ready to connect?' :
    value.includes('Waiting') ? 'Waiting for the ' + other : value;
  const welcome = viewer ? 'Receive patient messages. No camera or mic needed.' :
    wordMode ? 'Join with your camera, then start tracking below. Your microphone stays off.' :
    'Join to turn on your camera and microphone.';
  $('hint').textContent = value === 'Ready' ? welcome :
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
  // The patient's avatar greets once when the doctor is connected.
  if (online && role === 'patient' && signer && !greeted) { greeted = true; signer.say('Hello'); }
  if (!online) greeted = false;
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

// Live signing: one bubble per sentence, updated sign by sign and settled when the sentence ends.
let liveBubble=null, liveId=null;
function showLive(packet,mine) {
  if (!mine) caption('Patient signing', packet.text, packet.final?'live':'still signing');
  if (liveId!==packet.id || !liveBubble?.isConnected) liveBubble=bubble(packet.text,mine,mine?'You signed':'Patient signed · Live');
  else liveBubble.lastChild.textContent=packet.text;
  liveId=packet.id;
  liveBubble.classList.toggle('pending',!packet.final);
  liveBubble.scrollIntoView({block:'nearest'});
  if (packet.final) liveBubble=liveId=null;
  return packet.final;
}

function showApproved(packet,mine=false) {
  if (packet.live) {
    if (!showLive(packet,mine)) return;
  } else {
  bubble(packet.text,mine,packet.wordTest?'Confirmed word · Test':packet.practice?'Practice example':'Patient confirmed');
  if (!mine) caption('Patient signed', packet.text, packet.practice ? 'practice example' : packet.wordTest ? 'word test' : 'confirmed by patient');
  }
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

function bubble(text, mine = false, label='') {
  $('empty').hidden = true;
  const div = document.createElement('div');
  div.className = mine ? 'bubble mine' : 'bubble';
  const by = document.createElement('strong');
  by.textContent = label || (mine ? 'You' : name(other));
  div.append(by, document.createTextNode(text));
  $('log').append(div);
  div.scrollIntoView({block:'nearest'});
  return div;
}
$('composer').onsubmit = e => {
  e.preventDefault();
  const text = $('text').value.trim();
  if (text && session?.send(text)) {
    bubble(text, true);
    if (role === 'doctor') { signer?.say(text); $('speechStatus').textContent = ''; islPreview(); }
    $('text').value = '';
  }
};

function clearChat() {
  hideCaption();
  $('painLocation').hidden=true;
  $('painText').textContent='';
  $('log').replaceChildren();
  $('empty').hidden = false;
  $('text').value = '';
}

function leave(reason = '') {
  delete document.body.dataset.joined;
  attempt++;
  tracker.stop();
  $('tracking').disabled=true;
  paused=false;
  pauseLabel();
  session?.close();
  session = null;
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

$('mic').onclick = () => toggle('audio', $('mic'));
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
  if (!viewer && !navigator.mediaDevices?.getUserMedia) return leave('Open this page on localhost for camera access.');
  const ticket = ++attempt;
  $('error').textContent = '';
  $('join').disabled = true;
  status(wordMode ? (viewer?'Connecting':'Allow camera') : 'Allow camera and mic');
  try {
    const media = viewer ? new MediaStream() : await navigator.mediaDevices.getUserMedia({
      video:{width:{ideal:960},height:{ideal:540},frameRate:{ideal:30}}, audio:!wordMode
    });
    if (ticket !== attempt) return media.getTracks().forEach(track => track.stop());
    stream = $('local').srcObject = media;
    document.body.dataset.joined='true';
    for (const track of stream.getTracks()) track.onended = () => leave('A media device disconnected. Please rejoin.');
    $('join').hidden = true;
    $('controls').hidden = false;
    $('tracking').disabled = false;
    for (const id of ['mic','cam']) $(id).setAttribute('aria-pressed','false');
    $('mic').lastElementChild.textContent = 'Mute';
    $('cam').lastElementChild.textContent = 'Stop video';
    status('Connecting');
    session = call({room, role, stream, status, remote, message:incoming, approved:showApproved, channels:showChannels, fail:leave});
  } catch (err) {
    if (ticket === attempt) leave(err.name === 'NotAllowedError' ?
      'Camera or microphone access denied. Allow both in site settings and retry.' :
      'Camera or microphone unavailable. Check both devices and close other camera apps.');
  }
};
status('Ready');
showChannels({});
