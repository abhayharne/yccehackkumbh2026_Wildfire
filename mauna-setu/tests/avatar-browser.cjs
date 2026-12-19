// Browser integration for the doctor and patient pages without camera,
// microphone or network peers. The only replacement module is the transport.
const {chromium} = require('playwright-core');
const {spawn} = require('node:child_process');
const {once} = require('node:events');
const assert = require('node:assert/strict');

async function check() {
  const server = spawn(process.env.PYTHON || 'python',['signaling/server.py','--port','15176'],
    {stdio:['ignore','pipe','inherit']});
  let browser;
  try {
    await Promise.race([once(server.stdout,'data'), once(server,'exit').then(()=>{throw Error('Server exited')})]);
    browser = await chromium.launch({
      ...(process.env.CHROMIUM ? {executablePath:process.env.CHROMIUM} : {channel:'chrome'}),
      headless:true, args:['--enable-unsafe-swiftshader'],
    });
    const context = await browser.newContext();
    const errors = [];
    async function open(role, noGL=false) {
      const page = await context.newPage();
      page.setDefaultTimeout(10000);
      page.on('pageerror',e=>errors.push(e.message));
      // Keep local volunteers' clips out of this demo test.
      await page.route('**/avatar/clips.json',route=>route.fulfill({status:204}));
      await page.route('**/src/webrtc.js', route=>route.fulfill({contentType:'text/javascript',body:
        `export function call({channels,structured}) {
          const channel = new BroadcastChannel('avatar-test');
          channel.onmessage = e=>structured(e.data.buffer);
          channels({msg:{readyState:'open'}});
          return {send(packet){ channel.postMessage(packet); return true }, close(){ channel.close(); }};
        }`}));
      await page.addInitScript(noGL=>{
        navigator.mediaDevices.getUserMedia=async()=>new MediaStream();
        if (noGL) {
          const context = HTMLCanvasElement.prototype.getContext;
          HTMLCanvasElement.prototype.getContext = function(type,...args) {
            return type === 'webgl2' ? null : context.call(this,type,...args);
          };
        }
        window.SpeechRecognition=class {
          start(){window.speech=(transcript,isFinal)=>this.onresult({resultIndex:0,results:[{0:{transcript},isFinal}]})}
          abort(){}
        };
      },noGL);
      await page.goto('http://127.0.0.1:15176/'+role);
      return page;
    }
    const patient = await open('patient');
    const doctor = await open('doctor');
    assert.equal(await doctor.isVisible('#avatarBox'),false);
    for (const width of [390,780,1280]) {
      await patient.setViewportSize({width,height:850});
      assert.ok(await patient.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    }
    await patient.click('#previewMotion');
    const label = text=>patient.waitForFunction(t=>document.querySelector('#motionLabel').textContent===t,text);
    await label('HEAD');
    assert.match(await patient.innerText('#motionType'), /Preview.*Unverified/);
    assert.ok(await patient.isVisible('#figure'));
    await label('PAIN');
    assert.equal(await patient.textContent('#signChips .on'),'PAIN');
    assert.equal(await patient.innerText('#liveCaption'),'');
    assert.equal(await patient.isDisabled('#replay'),true);
    console.log('PASS Local 3D preview, changing signs, responsive layout');
    for (const page of [patient,doctor]) {
      await page.click('#join');
      await page.waitForFunction(()=>!document.querySelector('#text').disabled);
    }
    assert.equal(await patient.isVisible('#previewMotion'),false);
    await doctor.selectOption('#speechMode','browser');
    await doctor.click('#talk');
    await doctor.evaluate(()=>window.speech('Do you have fever',false));
    await patient.waitForFunction(()=>document.querySelector('#liveCaption').textContent.includes('fever'));
    assert.equal(await patient.getAttribute('#avatar','data-state'),'idle');
    await doctor.evaluate(()=>window.speech('Do you have fever?',true));
    await label('YOU');
    assert.equal(await patient.getAttribute('#avatar','data-mode'),'demo');
    await label('FEVER');
    await patient.waitForFunction(()=>document.querySelector('#avatar').dataset.state==='idle');
    await patient.click('#replay');
    await label('YOU');
    async function typed(text) {await doctor.fill('#typed',text); await doctor.click('#typedSend')}
    await typed('Do not take 0.5 mg after food.');
    await patient.waitForFunction(()=>document.querySelector('#signChips').textContent.includes('Caption only'));
    assert.equal(await patient.isDisabled('#replay'),true);
    assert.equal(await patient.getAttribute('#avatar','data-state'),'idle');
    await typed('Do you have chest pain?');
    await patient.waitForFunction(()=>document.querySelector('#avatar').dataset.mode==='text');
    assert.equal(await patient.isVisible('#figure'),false);
    console.log('PASS Draft, final, replay, interruption and unsupported phrase');
    await patient.close();
    const fallback = await open('patient',true);
    await fallback.waitForFunction(()=>document.querySelector('#avatarNote').textContent.includes('3D unavailable'));
    assert.equal(await fallback.isVisible('#previewTools'),false);
    await fallback.click('#join');
    await fallback.waitForFunction(()=>!document.querySelector('#text').disabled);
    await typed('Hello');
    await fallback.waitForFunction(()=>document.querySelector('#avatar').dataset.mode==='text');
    assert.match(await fallback.textContent('#liveCaption'),/Hello/);
    assert.deepEqual(errors,[]);
    console.log('PASS WebGL unavailable, caption and text retained');
  } finally {
    await browser?.close();
    server.kill();
  }
}
check().catch(e=>{console.error(e);process.exitCode=1});
