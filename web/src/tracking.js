import {setupReview} from './review.js';
import {openDetector, observe, unpack, words} from './holistic.js';
import {render} from './skeleton.js';
const $ = id=>document.getElementById(id);

export function setupTracking(role,share) {
  const patient = role==='patient';
  const wordMode=document.body.dataset.words==='true';
  const phraseMode=document.body.dataset.phrases==='true';
  let channel, local, cancel, generation=0, last=-1, expire, retry, active=false;
  const canvas = $('skeleton');
  const note = $('trackNote');
  const button = $('tracking');
  $('trackingTools').hidden=!patient;
  $('trackTitle').textContent=patient?'Your movement':'Patient movement';
  $('trackDescription').textContent=patient?
    'Tracking shares body, hand and face points. Skeleton only keeps your camera on locally.':
    'The patient can share movement with or without camera video.';
  const review=setupReview(role,share);
  if (phraseMode && patient) {
    $('trackTitle').textContent='Sign a phrase';
    $('trackDescription').textContent='Start tracking to share movement points. Sign up to five signs together. Lower both hands out of view for 1.1 seconds or select Finish phrase. Check the whole sentence once.';
  } else if (wordMode && patient) {
    $('trackTitle').textContent='Sign one word';
    $('trackDescription').textContent='Start tracking to share movement points. Sign for 1–2 seconds, then lower both hands out of view. Only the word you confirm goes to chat.';
  }
  function preview(packet) {
    $('phraseCapture').hidden=!packet?.active;
    $('trail').textContent=packet?.active ? (packet.trail.join(' → ') || 'Reading motion…') : '';
  }
  function captureCommand(type) {
    if (local?.readyState===WebSocket.OPEN) local.send(JSON.stringify({type}));
  }
  // Live mode: every recognised sign goes straight to the doctor. Nothing waits for a confirmation.
  function live(packet) {
    const sent=share({type:'approved',live:true,final:packet.final,id:packet.id,text:packet.text,location:packet.location});
    if (packet.final) {
      preview();
      $('localState').textContent='Ready for your next sign.';
      $('reviewStatus').textContent=(sent?'Sent to the doctor: ':'Doctor not connected. Recognised: ')+packet.text;
    } else {
      $('phraseCapture').hidden=false;
      $('trail').textContent=packet.words.map(w=>w.gloss).filter(g=>g!=='UNKNOWN').join(' → ');
      $('localState').textContent='Signing… Pause or lower your hands to finish the sentence.';
    }
  }
  $('finishPhrase').onclick=()=>captureCommand('finish');
  $('clearPhrase').onclick=()=>captureCommand('clear');
  function updateButton() {
    const resume = $('pauseVideo').getAttribute('aria-pressed')==='true';
    $('pauseVideo').disabled=channel?.readyState!=='open' || (!resume && !cancel);
  }
  function clear() {
    clearTimeout(expire);
    render(canvas,null);
    note.textContent=patient?'Tracking off':'Waiting for movement';
  }
  function paint(frame) {
    render(canvas,frame);
    const hands=frame[3]+frame[4];
    note.textContent = frame[5] || hands || frame[6] ?
      (hands===1?'1 hand':hands+' hands') + (frame[5]?' · Body':'')+(frame[6]?' · Face':'') :
      'Move into frame';
    clearTimeout(expire);
    expire=setTimeout(clear,1500);
  }
  function receive(event) {
    if(event.target!==channel) return;
    const frame=unpack(event.data);
    if (!frame || frame[1]<=last) return;
    last=frame[1];
    paint(frame);
  }
  function connectLocal() {
    if (!active) return;
    const socket=local=new WebSocket(wordMode?'ws://'+location.host+'/words':'ws://127.0.0.1:8000/ws');
    $('localState').textContent='Connecting to local receiver';
    socket.onmessage=e=>{
      if (socket!==local || !active) return;
      if (e.data==='received') {
        $('localState').textContent='Local receiver active · No trained model';
      } else if (e.data==='recognizing') {
        $('localState').textContent='Recognition active · Lower both hands to finish';
      } else {
        const packet=JSON.parse(e.data);
        if (packet.type==='wordStatus') {
          $('localState').textContent=packet.message;
          if (phraseMode || packet.live) preview(packet);
          if (packet.live) {
            $('reviewSettings').hidden=true;
            $('trackTitle').textContent='Sign to the doctor';
            $('trackDescription').textContent='Sign naturally. Each sign goes to the doctor as soon as you pause or lower your hands. There is no confirmation step.';
          }
        } else if (packet.type==='live') {
          live(packet);
        } else if (packet.type==='draft' && packet.phraseTest) {
          preview();
          $('localState').textContent='Phrase complete. Tracking resumes after sending or discarding.';
          review.incoming(packet,socket);
        } else if (packet.type==='cues') {
          const info=packet.calibrated?'Eyebrows calibrated':'Keep a neutral face for 3 seconds';
          $('cueState').textContent=[info,...packet.active].join(' / ');
        } else review.incoming(packet,socket);
      }
    };
    socket.onclose=()=>{
      if(socket!==local || !active) return;
      preview();
      review.reset();
      $('localState').textContent='Local receiver offline · Retrying';
      retry=setTimeout(connectLocal,3000);
    };
  }
  function frameReady(frame) {
    paint(frame);
    if(channel?.readyState==='open' && channel.bufferedAmount<words*8) channel.send(frame);
    if(local?.readyState===WebSocket.OPEN && local.bufferedAmount<words*8) local.send(frame);
  }
  function stop() {
    generation++;
    active=false;
    cancel?.();
    cancel=null;
    updateButton();
    clearTimeout(retry);
    local?.close();
    local=null;
    button.textContent='Start tracking';
    $('localState').textContent='';
    preview();
    review.reset();
    clear();
  }
  function failed(error) {
    console.warn('Landmark detector unavailable',error);
    stop();
    note.textContent='Tracking unavailable. Run python setup_tracking.py and reload.';
  }
  button.onclick=async()=>{
    if (active) return stop();
    active=true;
    const token=++generation;
    button.textContent='Stop tracking';
    note.textContent='Loading MediaPipe…';
    try {
      const detector=await openDetector();
      if (token!==generation) return detector.close();
      cancel=observe(detector,$('local'),frameReady,failed);
      updateButton();
      connectLocal();
    } catch(e) { if (token===generation) failed(e); }
  };
  clear();
  return {stop, updateButton, setPeer(next) {
    if (review.setPeer(next) && local) {
      preview();
      $('localState').textContent='';
      local.close();
      local=null;
      clearTimeout(retry);
      if (active && next) connectLocal();
    }
    if (next && active && cancel && !local) connectLocal();
  }, setChannel(next) {
    if (channel===next) return updateButton();
    if(channel) channel.onmessage=null;
    channel=next;
    updateButton();
    last=-1;
    if (!patient) {
      clear();
      if (next) next.onmessage=receive;
    }
  }};
}
