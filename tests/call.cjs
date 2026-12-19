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
  const script = "import asyncio\nfrom recognizer.server import listener\nasync def run():\n async with listener(15173,model_path=None,practice=True):\n  print('ready',flush=True)\n  await asyncio.Future()\nasyncio.run(run())";
  const proc=spawn(process.env.PYTHON || 'python',['-c',script],{stdio:['ignore','pipe','inherit'],windowsHide:true});
  servers.push(proc);
  await Promise.race([once(proc.stdout,'data'),once(proc,'exit').then(()=>{throw Error('Receiver failed')})]);
}
async function exercise() {
  let browser;
  try {
    await startReceiver();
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
      await tab.addInitScript(useChromeDevices => {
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
            super(...args);
            if (this.url.endsWith(':8000/ws')) window.landmarkReceiver = this;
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
      }, Boolean(process.env.CHROME_DEVICES));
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
    for (const [sender,receiver,text] of [[patient,doctor,'Hello <b>doctor</b>'],[doctor,patient,'नमस्कार 👋']]) {
      await sender.fill('#text',text);
      await sender.press('#text','Enter');
      await receiver.locator('.bubble:not(.mine)').filter({hasText:text}).waitFor();
      assert.equal(await receiver.locator('.bubble b').count(),0);
    }
    console.log('PASS: bidirectional chat, literal HTML and Unicode');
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
    await patient.evaluate(()=>{
      for (const packet of [{type:'live',id:'L1',final:false,text:'Hello…',words:[{gloss:'HELLO'}]},
                            {type:'live',id:'L1',final:true,text:'Hello, doctor.',words:[{gloss:'HELLO'},{gloss:'DOCTOR'}]}])
        window.landmarkReceiver.dispatchEvent(new MessageEvent('message',{data:JSON.stringify(packet)}));
    });
    await doctor.locator('.bubble:not(.pending)').filter({hasText:'Hello, doctor.'}).waitFor();
    assert.equal(await doctor.locator('.bubble').filter({hasText:'Hello'}).count(),2);
    assert.match(await doctor.innerText('#captionText'),/Hello, doctor\./);
    console.log('PASS: live signs reach the doctor without confirmation, one bubble per sentence');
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
    await patient.goto('http://127.0.0.1:15173/patient?room=demo&practice=1');
    await patient.click('#join');
    await Promise.all([connected(doctor),connected(patient)]);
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
