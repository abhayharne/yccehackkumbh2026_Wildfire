const {chromium} = require('playwright-core');
const {spawn} = require('node:child_process');
const assert = require('node:assert/strict');
const {once} = require('node:events');

const servers = [];
async function start(port, ...args) {
  const proc = spawn(process.env.PYTHON || 'python', ['signaling/server.py','--port',port,...args],
    {stdio:['ignore','pipe','inherit'], windowsHide:true});
  servers.push(proc);
  await Promise.race([once(proc.stdout,'data'), once(proc,'exit').then(() => {throw Error('Server startup failed')})]);
}
async function startReceiver() {
  // Keep the real test receiver separate from the patient's server on port 8000.
  const script = "import asyncio\nfrom recognizer.server import listener\nasync def run():\n async with listener(15173,model_path=None,practice=True,receiver_port=0) as server:\n  print('READY_PORT',server.sockets[0].getsockname()[1],flush=True)\n  await asyncio.Future()\nasyncio.run(run())";
  const program=process.env.TEST_OPENHANDS ? script.replace('practice=True','openhands=True') : script;
  const proc=spawn(process.env.PYTHON || 'python',['-c',program],{stdio:['ignore','pipe','inherit'],windowsHide:true});
  servers.push(proc);
  return new Promise((resolve,reject)=>{
    let output='';
    const timer=setTimeout(()=>reject(Error('Receiver startup timed out')),15000);
    proc.stdout.on('data',chunk=>{
      output+=chunk.toString();
      const match=output.match(/READY_PORT (\d+)/);
      if(match){clearTimeout(timer);resolve(Number(match[1]));}
    });
    proc.once('error',err=>{clearTimeout(timer);reject(err);});
    proc.once('exit',()=>{clearTimeout(timer);reject(Error('Receiver failed'));});
  });
}
async function exercise() {
  let browser;
  try {
    const receiverPort = await startReceiver();
    await start(15173, '--lan');
    await start(15174, '--connect', '127.0.0.1:15173');
    browser = await chromium.launch({channel:'chrome', headless:true, args:[
      '--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream','--mute-audio','--autoplay-policy=no-user-gesture-required','--disable-background-timer-throttling'
    ]});
    const errors = [];
    async function page(role, port=15173, room='demo') {
      const tab = await browser.newPage({viewport:{width:1280,height:820}});
      tab.setDefaultTimeout(35000);
      tab.on('websocket',ws=>ws.on('framereceived', e=>{
        if (!ws.url().endsWith('/signal')) return;
        const type = JSON.parse(e.payload).type;
        if (type!=='ice-candidate') console.log(role, type);
      }));
      tab.on('pageerror', err=>{console.error(err);errors.push(String(err))});
      tab.on('console', msg=>{if(msg.type()==='error') console.error(msg.text())});
      await tab.addInitScript(({useChromeDevices,receiverPort}) => {
        // A moving test pattern and an audio tone keep the two tabs independent.
        if (!useChromeDevices && navigator.mediaDevices) {
          navigator.mediaDevices.getUserMedia = async () => {
            const canvas = document.createElement('canvas');
            canvas.width = 320;
            canvas.height = 180;
            const ctx = canvas.getContext('2d');
            const timer = setInterval(()=>{
              ctx.fillStyle = '#135';
              ctx.fillRect(0,0,320,180);
              ctx.fillStyle = '#fff';
              ctx.fillRect(Math.floor(performance.now()/10)%300,75,20,20);
            },65);
            const video = canvas.captureStream(15).getVideoTracks()[0];
            const audio = new AudioContext();
            const tone = audio.createOscillator();
            const sink = audio.createMediaStreamDestination();
            tone.connect(sink);
            tone.start();
            await audio.resume();
            const cleanup = setInterval(()=>{
              if(video.readyState === 'ended') {
                clearInterval(timer);
                clearInterval(cleanup);
                tone.stop();
                audio.close();
              }
            },200);
            return new MediaStream([video,...sink.stream.getAudioTracks()]);
          };
        }

        const NativeSocket = window.WebSocket;
        window.WebSocket = class extends NativeSocket {
          constructor(...args) {
            if(typeof args[0]==='string' && args[0].startsWith('ws://127.0.0.1:8000/'))
              args[0]=args[0].replace('ws://127.0.0.1:8000/', 'ws://127.0.0.1:'+receiverPort+'/');
            super(...args);
            if (this.url.endsWith(':'+receiverPort+'/ws')) window.landmarkReceiver = this;
          }
        };
        const Original = window.RTCPeerConnection;
        window.RTCPeerConnection = class extends Original {
          constructor(...args) {
            super(...args);
            window.peer = this;
            window.testChannels = {};
            this.addEventListener('datachannel', e=>window.testChannels[e.channel.label] = e.channel);
          }
          createDataChannel(...args) {
            const link = super.createDataChannel(...args);
            return window.testChannels[link.label] = link;
          }
        };
      }, {useChromeDevices:Boolean(process.env.CHROME_DEVICES),receiverPort});
      await tab.goto('http://'+(process.env.TEST_HOST || '127.0.0.1')+':'+port+'/'+role+'?room='+room);
      return tab;
    }
    const patient = await page('patient');
    await patient.route('**/vendor/vision_bundle.mjs', route=>route.fulfill({
      path:'tests/fixture.mjs',contentType:'text/javascript'
    }));
    if (process.env.PREVIEW) await patient.screenshot({path:'.venv/preview.png'});
    const doctor = await page('doctor',15174);
    await doctor.click('#join');
    await doctor.waitForFunction(()=>document.querySelector('#status').textContent==='Waiting');
    // Test rejection and isolation at the signaling layer without opening extra cameras.
    const probe = (role,room)=>patient.evaluate(([role,room])=>new Promise((resolve,reject)=>{
      const socket = new WebSocket('ws://'+location.host+'/signal');
      const timeout = setTimeout(()=>{socket.close();reject(Error('No room response'))},15000);
      socket.onopen = ()=>socket.send(JSON.stringify({type:'join',role,room}));
      socket.onmessage = event=>{
        clearTimeout(timeout);
        socket.close();
        resolve(JSON.parse(event.data));
      };
    }),[role,room]);
    assert.match((await probe('doctor','demo')).message,/already taken/);
    assert.equal((await probe('patient','another-room')).type,'waiting');
    console.log('PASS: waiting room, occupied role, room isolation');
    await patient.click('#join');
    async function connected(tab) {
      try {
        await tab.waitForFunction(()=>window.peer?.connectionState==="connected" && document.querySelectorAll(".channels .open").length===3);
        const mediaReady = async()=>tab.evaluate(async()=>{
          if (window.peer?.connectionState!=='connected' ||
              document.querySelectorAll('.channels .open').length!==3 ||
              !document.querySelector('#remote').videoWidth ||
              !document.querySelector('#local').videoWidth) return false;
          const stats = [...(await window.peer.getStats()).values()].filter(s=>s.type==='inbound-rtp');
          return stats.some(s=>s.kind==='audio' && s.bytesReceived>0) &&
                 stats.some(s=>s.kind==='video' && s.framesDecoded>0);
        });
        for(let i=0;i<100 && !(await mediaReady());i++) await new Promise(r=>setTimeout(r,100));
        assert.ok(await mediaReady(), 'Both incoming tracks must carry data');
      } catch(e) {
        console.error(errors, await tab.evaluate(()=>[document.body.innerText,window.peer?.iceConnectionState,
          document.querySelector('#remote').videoWidth]));
        throw e;
      }
      const options = await tab.evaluate(()=>Object.fromEntries(Object.entries(window.testChannels)
        .map(([name,ch])=>[name,[ch.ordered,ch.maxRetransmits,ch.readyState]])));
      assert.deepEqual(options,{kp:[false,0,'open'],msg:[true,null,'open'],ping:[true,null,'open']});
    }
    await Promise.all([connected(patient),connected(doctor)]);
    console.log('PASS: audio bytes, decoded video, local previews, three channel configurations on both sides');
    if (process.env.TEST_OPENHANDS) {
      await patient.click('#tracking');
      await patient.locator('#singleSign').waitFor();
      assert.match(await patient.locator('#signList').textContent(), /HELLO/);
      await patient.click('#signToggle');
      await patient.waitForFunction(()=>document.querySelector('#signToggle').textContent==='Finish sign');
      await patient.waitForTimeout(1800);
      await patient.click('#signToggle');
      await patient.locator('#choices button').first().waitFor();
      assert.equal(await patient.locator('#choices button').count(),3);
      assert.ok(await patient.isDisabled('#approve'));
      assert.equal(await doctor.locator('.bubble').count(),0);
      await patient.locator('#choices button').first().click();
      await patient.waitForFunction(()=>!document.querySelector('#approve').disabled);
      const sign=await patient.innerText('#sentence');
      assert.match(sign,/Selected sign/);
      assert.equal(await doctor.locator('.bubble').count(),0);
      await patient.click('#approve');
      await doctor.locator('.bubble').filter({hasText:sign}).waitFor();
      assert.equal(await doctor.locator('.bubble').count(),1);
      await patient.waitForFunction(()=>!document.querySelector('#signToggle').disabled);
      assert.deepEqual(errors,[]);
      console.log('PASS: Real OpenHands checkpoint on synthetic poses, three choices, manual confirmation and WebRTC delivery');
      return;
    }
    for (const [sender,receiver,text] of [[patient,doctor,'Hello <b>doctor</b>'],[doctor,patient,'नमस्कार 👋']]) {
      await sender.fill('#text',text);
      await sender.press('#text','Enter');
      await receiver.locator('.bubble:not(.mine)').filter({hasText:text}).waitFor();
      assert.equal(await receiver.locator('.bubble b').count(),0);
    }
    console.log('PASS: bidirectional chat, literal HTML and Unicode');

    // ---- Steps 8-10: return path, accessibility controls and latency ------------------------------
    for (const tab of [patient, doctor])
      await tab.waitForFunction(()=>/Clock offset/.test(document.querySelector('#clockInfo').textContent));
    assert.equal(await patient.locator('#doctorVoice').isVisible(), false);
    assert.equal(await doctor.locator('#patientReturn').isVisible(), false);
    assert.equal(await doctor.locator('#captionDock').isVisible(), false);
    assert.match(await patient.innerText('#avatarNote'), /No recorded sign motion/);
    const rowState = (tab,kind)=>tab.evaluate(k=>{
      const row=document.querySelector(`#latRows tr[data-kind="${k}"]`);
      return {n:Number(row.children[2].textContent),state:row.dataset.state};
    },kind);
    const typed = async text=>{
      await doctor.fill('#typed',text);
      await doctor.click('#typedSend');
    };
    // The doctor's words reach the patient as captions and SOV glosses, and the patient's screen flashes.
    await doctor.fill('#typed','Do you have fever? Take this medicine twice a day');
    await Promise.all([
      patient.waitForFunction(()=>document.body.classList.contains('attention')),
      doctor.click('#typedSend')]);
    await patient.waitForFunction(()=>document.querySelector('#liveCaption').textContent.includes('twice a day'));
    await patient.waitForFunction(()=>document.querySelector('#signChips').textContent.includes('Caption only'));
    assert.match(await patient.innerText('#signChips'),/twice a day/);
    assert.match(await doctor.innerText('#noSign'),/Caption only/);
    assert.match(await doctor.innerText('#heard'),/Patient sees: Do you have fever/);
    assert.equal(await doctor.locator('#doctorChips .chip.sign').count(),0);
    assert.equal(await patient.locator('#signChips .chip.sign').count(),0);
    await typed('Do you have fever? When did you have a fever?');
    await patient.waitForFunction(()=>document.querySelectorAll('#signChips .chip.sign').length===5);
    assert.deepEqual(await patient.locator('#signChips .chip').allInnerTexts(),
      ['YOU','FEVER','? eyebrows up','|','WHEN','YOU','FEVER','?']);
    assert.equal(await doctor.locator('#doctorChips .chip.sign').count(),5);
    assert.ok(await patient.evaluate(()=>parseFloat(getComputedStyle(document.querySelector('#liveCaption')).fontSize)>=28));
    // Caption size and colour are the patient's to control.
    const size=()=>patient.evaluate(()=>getComputedStyle(document.querySelector('#captionDock')).getPropertyValue('--cap-size'));
    const before=await size();
    await patient.click('#capLarger');
    assert.notEqual(await size(),before);
    await patient.selectOption('#capTheme','white');
    assert.equal(await patient.evaluate(()=>getComputedStyle(document.querySelector('#liveCaption')).color),'rgb(255, 255, 255)');
    await patient.selectOption('#capTheme','yellow');
    // Let the avatar finish, then collect enough one-word samples (sent one at a time) for a verdict.
    const avatarIs = state=>patient.waitForFunction(s=>document.querySelector('#avatar').dataset.state===s,state);
    for (let i=0;i<5;i++) {
      await avatarIs('idle');
      await new Promise(r=>setTimeout(r,250));
      await typed('Hello');
      await avatarIs('playing');
    }
    await avatarIs('idle');
    await patient.waitForFunction(()=>Number(document.querySelector('#latRows tr[data-kind="d2p_caption"]').children[2].textContent)>=5);
    await doctor.waitForFunction(()=>Number(document.querySelector('#latRows tr[data-kind="d2p_caption"]').children[2].textContent)>=5);
    assert.equal((await rowState(patient,'d2p_caption')).state,'pass');
    assert.equal((await rowState(doctor,'d2p_caption')).state,'pass');
    const motion = await rowState(patient,'d2p_signs');
    if (await patient.isVisible('#figure')) {
      assert.ok(motion.n>=3);
      assert.notEqual(motion.state,'fail');
    } else {
      assert.equal(motion.n,0,'No motion latency samples for text-only playback');
    }
    console.log('PASS: doctor typing -> live captions, glosses, caption-only fallback, alert flash, size/colour controls');
    console.log('PASS: clock sync and doctor-to-patient latency measured on both screens (caption and sign start)');

    // Patient -> doctor: confirmed sentences with signs, TTS hook and latency. Packets are sent
    // straight on the real channel so the test needs no recogniser.
    const approve = extra=>patient.evaluate(extra=>{
      const sentAt = performance.timeOrigin + performance.now();
      const packet = {type:'approved',text:'I have stomach pain.',location:'STOMACH',practice:false,
        words:[{gloss:'STOMACH',score:91},{gloss:'PAIN',score:88}],
        timing:{recognizerMs:700,reviewMs:2500,sentAt},...extra};
      window.testChannels.msg.send(new TextEncoder().encode(JSON.stringify(packet)));
    },extra);
    await approve({});
    await doctor.locator('.bubble').filter({hasText:'Signs: STOMACH 91% · PAIN 88%'}).waitFor();
    assert.match(await doctor.innerText('#painLocation'),/STOMACH/);
    for (let i=0;i<4;i++) await approve({});
    await doctor.waitForFunction(()=>Number(document.querySelector('#latRows tr[data-kind="p2d_machine"]').children[2].textContent)>=5);
    await patient.waitForFunction(()=>Number(document.querySelector('#latRows tr[data-kind="p2d_machine"]').children[2].textContent)>=5);
    assert.equal((await rowState(doctor,'p2d_machine')).state,'pass');
    assert.equal((await rowState(patient,'p2d_machine')).state,'pass');
    assert.equal((await rowState(doctor,'p2d_review')).state,'info');
    const machine = await doctor.evaluate(()=>[...document.querySelectorAll('#latRows tr[data-kind="p2d_machine"] td')].map(td=>td.textContent));
    assert.ok(parseFloat(machine[3])>=0.7, 'machine time includes the 0.7 s recognition time: '+machine);
    // Practice examples, oversize text and unexpected packet types must not touch the statistics.
    const bubbles = await doctor.locator('.bubble').count();
    await approve({practice:true});
    await approve({text:'x'.repeat(600)});
    await patient.evaluate(()=>window.testChannels.msg.send(new TextEncoder().encode(JSON.stringify({type:'caption',u:1,text:'forged',at:1,sentAt:1}))));
    await doctor.locator('.bubble').filter({hasText:'Practice example'}).waitFor();
    await new Promise(r=>setTimeout(r,300));
    assert.equal(await doctor.locator('.bubble').count(), bubbles+1);
    assert.equal((await rowState(doctor,'p2d_machine')).n, 5);
    console.log('PASS: confirmed sentence shows signs and confidence, latency pass/fail, practice and forged packets ignored');

    const [download] = await Promise.all([doctor.waitForEvent('download'), doctor.click('#latCsv')]);
    const csv = require('node:fs').readFileSync(await download.path(),'utf8');
    assert.match(csv.split('\n')[0], /^time,source,metric,ms,note$/);
    assert.match(csv, /,local,p2d_machine,/);
    assert.match(csv, /,reported,d2p_caption,/);
    console.log('PASS: latency CSV export');
    await patient.click('#tracking');
    await patient.waitForFunction(()=>document.querySelector('#localState').textContent.includes('active'));
    await doctor.waitForFunction(()=>document.querySelector('#trackNote').textContent.includes('2 hands'));
    await patient.evaluate(()=>{
      const data=JSON.stringify({type:'draft',words:[{gloss:'FIXTURE_ONLY',score:0.876}]});
      window.landmarkReceiver.dispatchEvent(new MessageEvent('message',{data}));
    });
    assert.equal(await patient.locator('#gloss').innerText(),'FIXTURE_ONLY 88%');
    assert.equal(await doctor.locator('#gloss').textContent(),'');
    assert.equal(await doctor.locator('#log').filter({hasText:'FIXTURE_ONLY'}).count(),0);
    console.log('PASS: unconfirmed test draft appears only on the patient screen');
    await patient.click('#pauseVideo');
    await patient.waitForFunction(()=>document.querySelector('#pauseVideo').getAttribute('aria-pressed')==='true');
    assert.ok(await patient.evaluate(()=>window.peer.getSenders().every(s=>s.track?.kind!=='video') &&
      document.querySelector('#local').srcObject.getVideoTracks()[0].enabled));
    const first=await doctor.evaluate(()=>document.querySelector('#skeleton').toDataURL());
    await doctor.waitForFunction(before=>document.querySelector('#skeleton').toDataURL()!==before &&
      document.querySelector('#trackNote').textContent.includes('2 hands'), first);
    await patient.click('#pauseVideo');
    await patient.waitForFunction(()=>window.peer.getSenders().some(s=>s.track?.kind==='video'));
    await patient.click('#tracking');
    await doctor.waitForFunction(()=>document.querySelector('#trackNote').textContent.includes('Waiting'));
    assert.equal(await patient.locator('#draft').isVisible(),false);
    assert.equal(await patient.locator('#gloss').textContent(),'');
    console.log('PASS: synthetic detector, real WebSocket receiver, moving remote canvas without outgoing video, resume and stale clearing');
    for (const [button,kind] of [['mic','audio'],['cam','video']]) {
      for (const expected of [false,true]) {
        await patient.click('#'+button);
        assert.equal(await patient.evaluate(k=>document.querySelector('#local').srcObject.getTracks()
          .find(t=>t.kind===k).enabled, kind),expected);
      }
    }
    await patient.evaluate(()=>{window.oldTracks=document.querySelector('#local').srcObject.getTracks()});
    await patient.click('#leave');
    assert.ok(await patient.evaluate(()=>window.oldTracks.every(t=>t.readyState==='ended')));
    await doctor.waitForFunction(()=>document.querySelector('#status').textContent.includes('left') && document.querySelector('#send').disabled);
    assert.equal(await doctor.locator('.bubble').count(),0);
    await patient.click('#join');
    await patient.waitForFunction(()=>document.querySelector('#status').textContent === 'Connected');
    await Promise.all([connected(doctor),connected(patient)]);
    await patient.click('#leave');
    await doctor.waitForFunction(()=>document.querySelector('#send').disabled);
    // Serve a tiny synthetic clip library so the avatar's drawing and blending code really runs.
    const clipRows = shift=>{
      const data=[];
      for (let f=0;f<10;f++) {
        const row=new Array(170).fill(0);
        row[1]=row[2]=row[3]=1;                          // right hand, pose and face visible
        const set=(p,x,y)=>{row[4+2*p]=x;row[5+2*p]=y};
        set(45,.35,.58);set(46,.65,.58);set(42,.5,.4);
        for (let i=21;i<42;i++) set(i,.5+shift+f*.02,.62-i*.002);
        data.push(...row);
      }
      return data;
    };
    await patient.route('**/avatar/clips.json', route=>route.fulfill({contentType:'application/json',
      body:JSON.stringify({version:1,aspect:1,fps:30,frames:10,width:170,clips:{HELLO:clipRows(0),YOU:clipRows(.1)}})}));
    await patient.goto('http://127.0.0.1:15173/patient?room=demo&practice=1');
    await patient.click('#join');
    await Promise.all([connected(doctor),connected(patient)]);
    await patient.waitForFunction(()=>document.querySelector('#avatarNote').textContent.includes('2 of 45 signs'));
    await doctor.fill('#typed','Hello you');
    await doctor.click('#typedSend');
    // The right hand is drawn in amber. Seeing it proves clip frames reached the skeleton renderer.
    await patient.waitForFunction(()=>{
      const canvas=document.querySelector('#avatar');
      const {data}=canvas.getContext('2d').getImageData(0,0,canvas.width,canvas.height);
      for (let i=0;i<data.length;i+=4)
        if (data[i]>240 && data[i+1]>190 && data[i+1]<215 && data[i+2]>105 && data[i+2]<130 && data[i+3]===255) return true;
      return false;
    });
    await patient.waitForFunction(()=>document.querySelectorAll('#signChips .chip.on').length===1);
    await patient.waitForFunction(()=>document.querySelector('#avatar').dataset.state==='idle');
    console.log('PASS: avatar plays recorded clips (hand drawn, chip highlighted, returns to idle)');
    async function example(value) {
      await patient.selectOption('#sampleKey',value);
      await patient.click('#sample');
      await patient.locator('#draft').waitFor({state:'visible'});
    }
    await example('allergy');
    assert.equal(await patient.innerText('#sentence'),'I have no medicine allergies.');
    assert.equal(await doctor.locator('.bubble').count(),0);
    await patient.click('#discard');
    await patient.locator('#draft').waitFor({state:'hidden'});
    assert.equal(await doctor.locator('.bubble').count(),0);
    await example('uncertain');
    assert.equal(await patient.locator('#choices button').count(),3);
    assert.equal(await patient.isDisabled('#approve'),true);
    await patient.locator('#choices button').filter({hasText:'STOMACH'}).click();
    await patient.waitForFunction(()=>document.querySelector('#sentence').textContent==='I have stomach pain.');
    assert.equal(await doctor.locator('.bubble').count(),0);
    if (process.env.PREVIEW) await patient.locator('.motion').screenshot({path:'.venv/review.png'});
    await patient.click('#approve');
    await doctor.locator('.bubble').filter({hasText:'I have stomach pain.'}).waitFor();
    assert.equal(await doctor.locator('.bubble').count(),1);
    assert.match(await doctor.innerText('#painLocation'),/STOMACH/);
    assert.match(await doctor.innerText('#log'),/Practice example/);
    await example('clarify');
    assert.equal(await patient.isDisabled('#approve'),true);
    await patient.locator('#choices button').filter({hasText:'on two nights'}).click();
    await patient.waitForFunction(()=>document.querySelector('#sentence').textContent==='I vomited on two nights.');
    assert.equal(await doctor.locator('.bubble').count(),1);
    await patient.click('#discard');
    await patient.locator('#draft').waitFor({state:'hidden'});
    await example('headache');
    await doctor.click('#leave');
    await patient.locator('#draft').waitFor({state:'hidden'});
    assert.equal(await patient.locator('#sentence').textContent(),'');
    console.log('PASS: practice draft, discard, Top-3 correction, explicit confirmation, location and disconnect cleanup');
    assert.deepEqual(errors,[]);
    console.log('PASS: mute, video toggle, device release, peer departure and rejoin');
  } finally {
    await browser?.close();
    for (const proc of servers) proc.kill();
  }
}
exercise().catch(err=>{console.error(err); process.exitCode=1});
