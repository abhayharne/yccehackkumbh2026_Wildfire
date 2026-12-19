import {setupReview} from './review.js';
import {openDetector, observe, unpack, words, openHandsPose} from './holistic.js';
import {render} from './skeleton.js';
const $ = id=>document.getElementById(id);

export function setupTracking(role,share) {
  const patient = role==='patient';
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
  const toggle=$('signToggle');
  let single=false, recording=false;
  function resetSign() {
    single=recording=false;
    $('singleSign').hidden=true;
    $('signState').textContent='';
    $('reviewSettings').hidden=!patient || new URLSearchParams(location.search).get('practice')==='1';
    toggle.disabled=true;
  }
  function signState(packet) {
    single=true;
    $('singleSign').hidden=false;
    $('reviewSettings').hidden=true;
    $('autoHello').checked=false;
    $('localState').textContent='Pretrained INCLUDE model connected. Confirm each sign before sharing.';
    if (packet.labels) $('signList').textContent=packet.labels.join(' / ');
    recording=packet.state==='capturing';
    toggle.disabled=false;
    toggle.textContent=recording?'Finish sign':'Start sign';
    $('signState').textContent=packet.error || (recording?'Signing now':'');
  }
  toggle.onclick=()=>{
    if (!single || local?.readyState!==WebSocket.OPEN || toggle.disabled) return;
    toggle.disabled=true;
    local.send(JSON.stringify({type:recording?'finish':'begin'}));
    if (recording) {
      recording=false;
      $('signState').textContent='Checking sign...';
    }
  };
  function connectLocal() {
    if (!active) return;
    const socket=local=new WebSocket('ws://127.0.0.1:8000/ws');
    $('localState').textContent='Connecting to local receiver';
    socket.onmessage=e=>{
      if (socket!==local || !active) return;
      if(e.data==='receiver-ready') {socket.modelReady=true;return;}
      if (e.data==='received') {
        $('localState').textContent='Local receiver active · No trained model';
      } else if (e.data==='recognizing') {
        $('localState').textContent='Recognition active · Lower both hands to finish';
      } else {
        const packet=JSON.parse(e.data);
        if (packet.type==='openhands') return signState(packet);
        if (packet.mode==='openhands') {
          recording=false;
          toggle.disabled=true;
          toggle.textContent='Start sign';
          $('signState').textContent='Review your choices below.';
        }
        if (packet.type==='cues') {
          const info=packet.calibrated?'Eyebrows calibrated':'Keep a neutral face for 3 seconds';
          $('cueState').textContent=[info,...packet.active].join(' / ');
        } else review.incoming(packet,socket);
      }
    };
    socket.onclose=()=>{
      if(socket!==local || !active) return;
      resetSign();
      review.reset();
      $('localState').textContent='Local receiver offline · Retrying';
      retry=setTimeout(connectLocal,3000);
    };
  }
  function frameReady(frame,result) {
    paint(frame);
    if(channel?.readyState==='open' && channel.bufferedAmount<words*8) channel.send(frame);
    if(local?.readyState===WebSocket.OPEN && local.bufferedAmount<words*8) {
      if (!single) {
        if (local.modelReady) local.send(frame);
      } else if (recording) local.send(openHandsPose(result));
    }
  }
  function stop() {
    generation++;
    active=false;
    cancel?.();
    cancel=null;
    updateButton();
    clearTimeout(retry);
    resetSign();
    local?.close();
    local=null;
    button.textContent='Start tracking';
    $('localState').textContent='';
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
      await $('local').play();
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
      resetSign();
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
