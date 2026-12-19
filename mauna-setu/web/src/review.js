const $ = id=>document.getElementById(id);

// Review commands travel only to localhost. Only a matching approval can cross WebRTC.
export function setupReview(role,share) {
  const patient=role==='patient';
  const practice=patient && new URLSearchParams(location.search).get('practice')==='1';
  let peer, socket, pending, requested, demoSocket, timer;
  // Latency bookkeeping for the phrase being reviewed. Corrections keep the original phrase timing.
  let phrase = null, recognizerMs = null, firstShown = 0;
  $('practice').hidden=!practice;
  $('reviewSettings').hidden=!patient || practice;
  if (practice) {
    $('trackingTools').hidden=true;
    $('trackTitle').textContent='Sentence review';
    $('trackDescription').textContent='Choose a sample to review before sharing it with the other tab.';
    $('skeleton').hidden=true;
    $('trackNote').hidden=true;
  }

  function clear() {
    clearTimeout(timer);
    pending=requested=socket=null;
    $('draft').hidden=true;
    for (const id of ['gloss','sentence','gate','choices','signals']) $(id).replaceChildren();
    $('sample').disabled=peer?.readyState!=='open';
    $('sampleKey').disabled=false;
  }

  function command(type, fields={}) {
    if (!pending || socket?.readyState!==WebSocket.OPEN) return;
    if (type==='confirm') {
      if (peer?.readyState!=='open' || requested || !pending.text || pending.action==='retry') return;
      requested=pending.id;
      $('approve').disabled=true;
    }
    socket.send(JSON.stringify({type,id:pending.id,...fields}));
  }

  function track(packet) {
    if (packet.phrase===phrase) return;
    phrase=packet.phrase;
    firstShown=performance.now();
    const t=packet.timing;
    // Time from the hands dropping to this draft appearing: the rest rule plus processing.
    const ms=t && Number.isFinite(t.frameAt) && Number.isFinite(t.restMs) ? t.restMs+firstShown-t.frameAt : NaN;
    recognizerMs=ms>=0 && ms<60000 ? ms : null;
  }

  function outgoing(packet) {
    const words=pending.words.map(w=>({gloss:w.gloss,score:Math.round(w.score*100),picked:!!w.picked}));
    const timing=!packet.practice && recognizerMs!==null ?
      {recognizerMs,reviewMs:Math.max(0,performance.now()-firstShown)} : undefined;
    return {...packet,words,timing};
  }

  function draw(packet,source) {
    clear();
    track(packet);
    pending=packet;
    socket=source;
    $('sample').disabled=true;
    $('sampleKey').disabled=true;
    $('reviewStatus').textContent='';
    $('draft').hidden=false;
    $('reviewTitle').textContent=packet.practice?'Practice · Sample signs only':'Private draft · Check the meaning';
    if (packet.mode==='openhands') $('reviewTitle').textContent='Private draft - Choose one sign';
    $('gloss').textContent=packet.mode==='openhands' && !packet.text ? '' : packet.words.map(w=>w.gloss+(w.picked?' (chosen)':' '+Math.round(w.score*100)+'%')).join(' · ');
    $('sentence').textContent=packet.text || '';
    const signals=(packet.cues||[]).map(c=>({NEG:'Head shake',NOD:'Nod',QUESTION:'Raised eyebrows'})[c]);
    if (packet.location) signals.push('Location: '+packet.location);
    $('signals').textContent=signals.filter(Boolean).join(' · ');
    const cannotShare=!packet.text || packet.action==='retry' || peer?.readyState!=='open';
    $('approve').disabled=cannotShare;
    $('approve').textContent=packet.practice?'Send practice example':'Confirm and send';
    $('arm').hidden=!packet.gestureAllowed || cannotShare;
    $('arm').disabled=false;
    $('gate').textContent=packet.reason || (packet.high?'Check the clinical details and any negation before sending.':
      'Check the sentence before sending.');
    packet.words.forEach((w,i)=>{
      if (!w.options?.length || (packet.mode!=='openhands' && w.score>=.80 && w.gloss!=='UNKNOWN')) return;
      const group=document.createElement('div');
      const label=document.createElement('strong');
      label.textContent='Sign '+(i+1);
      group.append(label);
      w.options.forEach((choice,j)=>{
        const button=document.createElement('button');
        button.textContent=choice.gloss+' '+Math.round(choice.score*100)+'%';
        if (packet.mode==='openhands') button.setAttribute('aria-pressed',String(!!w.picked && w.gloss===choice.gloss));
        button.onclick=()=>command('choose',{word:i,option:j});
        group.append(button);
      });
      $('choices').append(group);
    });
    if (packet.meanings?.length) {
      const group=document.createElement('div');
      packet.meanings.forEach((text,index)=>{
        const button=document.createElement('button');
        button.textContent=text;
        button.onclick=()=>command('clarify',{option:index});
        group.append(button);
      });
      $('choices').append(group);
    }
    if (packet.action==='auto' && $('autoHello').checked && !packet.practice && !cannotShare)
      command('confirm');
  }

  function incoming(packet,source) {
    if (!patient || source.readyState!==WebSocket.OPEN) return;
    if (packet.type==='draft') return draw(packet,source);
    if (!pending || source!==socket || packet.id!==pending.id) return;
    if (packet.type==='approved' && (requested===packet.id || $('arm').disabled && pending.gestureAllowed)) {
      const matches=packet.text===pending.text && packet.location===pending.location && packet.practice===pending.practice;
      const ok=matches && peer?.readyState==='open' && share(outgoing(packet));
      phrase=null;
      clear();
      $('reviewStatus').textContent=ok?'Sent to the doctor.':'Not sent. Check the call and sign again.';
    } else if (packet.type==='cleared') {
      phrase=null;
      clear();
      $('reviewStatus').textContent='Discarded. Sign again when ready.';
    } else if (packet.type==='armed') {
      $('arm').disabled=true;
      $('gate').textContent='Nod or hold a thumbs-up within six seconds. Shake your head to cancel gesture mode.';
      timer=setTimeout(disarm,6100);
    } else if (packet.type==='disarmed') disarm();
  }

  function disarm() {
    clearTimeout(timer);
    $('arm').disabled=false;
    $('gate').textContent='Gesture mode ended. Review the draft or sign again.';
  }

  $('approve').onclick=()=>command('confirm');
  $('discard').onclick=()=>command('discard');
  $('arm').onclick=()=>command('arm');
  $('sample').onclick=()=>{
    if (peer?.readyState!=='open' || pending) return;
    $('sample').disabled=true;
    $('sampleKey').disabled=true;
    const key=$('sampleKey').value;
    const send=()=>demoSocket.send(JSON.stringify({type:'sample',key}));
    if (demoSocket?.readyState===WebSocket.OPEN) return send();
    const ws=demoSocket=new WebSocket('ws://127.0.0.1:8000/practice');
    ws.onopen=()=>{if (demoSocket===ws) send();};
    ws.onmessage=e=>{if (demoSocket===ws) incoming(JSON.parse(e.data),ws);};
    ws.onclose=()=>{
      if (demoSocket!==ws) return;
      clear();
      $('reviewStatus').textContent='Start the local server with python run.py --practice.';
    };
  };
  function reset() {
    const previous=demoSocket;
    demoSocket=null;
    previous?.close();
    phrase=null;
    clear();
    $('autoHello').checked=false;
    $('cueState').textContent=$('reviewStatus').textContent='';
  }

  return {incoming,reset,setPeer(next){
    const changed=peer!==next;
    peer=next;
    if (changed || peer?.readyState==='closed') reset();
    $('sample').disabled=!!pending || next?.readyState!=='open';
    return changed;
  }};
}
