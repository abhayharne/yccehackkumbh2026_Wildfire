import {openDetector, observe, unpack, words} from './holistic.js';
import {render} from './skeleton.js';
const $ = id=>document.getElementById(id);

export function setupTracking(role) {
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
    const socket=local=new WebSocket('ws://127.0.0.1:8000/ws');
    $('localState').textContent='Connecting to local receiver';
    socket.onmessage=e=>{
      if (socket!==local || !active) return;
      if (e.data==='received') {
        $('localState').textContent='Local receiver active · No trained model';
      } else if (e.data==='recognizing') {
        $('localState').textContent='Recognition active · Lower both hands to finish';
      } else {
        const packet=JSON.parse(e.data);
        if (packet.type!=='draft') return;
        $('gloss').textContent=packet.words.map(w=>w.gloss+' '+Math.round(w.score*100)+'%').join('  ·  ');
        $('draft').hidden=false;
      }
    };
    socket.onclose=()=>{
      if(socket!==local || !active) return;
      $('draft').hidden=true;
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
    $('gloss').textContent='';
    $('draft').hidden=true;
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
  return {stop, updateButton, setChannel(next) {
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
