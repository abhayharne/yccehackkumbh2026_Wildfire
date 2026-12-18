const $=id=>document.getElementById(id);
const frame=(side,selector)=>$(side).contentDocument?.querySelector(selector);
const wait=ms=>new Promise(r=>setTimeout(r,ms));
const until=async check=>{for(let i=0;i<260;i++){if(check())return;await wait(100)}throw Error('Timeout')};
function say(value){$('note').textContent=value}
function send(side,field,button,words){
 const input=frame(side,field);
 if(!input||input.disabled||input.value)return;
 input.value=words;
 frame(side,button).click();
}
const views={
 video:['.stage','.stage','Both sides use WebRTC. Use the tabs above to see what each participant receives.'],
 chat:['.chat','.chat','Type on either side to send a message over the encrypted data channel.'],
 signs:['#patientReturn','#doctorVoice','Type on the doctor side and select Show to patient. Sign words appear as text because recorded motion clips are unavailable.'],
 motion:['.motion','.motion','These are sample coordinates sent through the real data channel. Try Skeleton only to pause the patient video.'],
 latency:['#latency','#latency','The clocks and typed caption measurements are live. Speech and sign recognition have no real input in this demo.']
};
function view(key){
 const [a,b,tip]=views[key];
 for(const btn of document.querySelectorAll('[data-view]'))btn.setAttribute('aria-pressed',btn.dataset.view===key);
 say(tip);
 for(const [s,target] of [['p',a],['d',b]]){
  const doc=$(s).contentDocument;
  if(!doc?.body)continue;
  doc.body.dataset.panel=key;
  const section=doc.querySelector(target);
  if(section)$(s).contentWindow.scrollTo(0,Math.max(0,section.getBoundingClientRect().top+$(s).contentWindow.scrollY-6))
 }
}
for(const b of document.querySelectorAll('[data-view]'))b.onclick=()=>view(b.dataset.view);
$('restart').onclick=()=>location.reload();
const ready=s=>frame(s,'#status')?.textContent==='Connected'&&frame(s,'#security')?.textContent.includes('DTLS-SRTP');
async function run(){
 await until(()=>frame('d','#key') && frame('p','#join')?.textContent==='Start video call' && !frame('p','#join').disabled);
 const response=await fetch('/demo-session',{headers:{'X-Demo':'local'}});
 if(!response.ok)throw Error('Demo session unavailable');
 frame('d','#key').value=await response.text();
 frame('d','#submit').click();
 await until(()=>frame('d','#status')?.textContent.includes('No patients'));
 $('ds').textContent='Signed in';
 $('ps').textContent='Requesting a call';
 say('The patient taps Start video call. No code or separate invitation is needed.');
 await wait(900);
 frame('p','#join').click();
 await until(()=>frame('d','dialog[open] #calls button'));
 $('ps').textContent='Waiting for doctor';
 $('ds').textContent='Incoming call';
 say('Only the doctor gets the invitation. The demo will select Answer in a moment.');
 await wait(2100);
 frame('d','dialog[open] #calls button')?.click();
 await until(()=>ready('p') && ready('d') && !frame('d','#typed').disabled && !frame('p','#text').disabled);
 $('ps').textContent=$('ds').textContent='Connected · DTLS-SRTP';
 view('video');
 send('p','#text','#send','Hello! Can we use captions today?');
 await wait(400);
 send('d','#text','#send','Yes, I can type for you.');
 await until(()=>frame('p','#clockInfo')?.textContent.includes('round trip'));
 send('d','#typed','#typedSend','Hello. How can I help you?');
 if(frame('p','#tracking').textContent==='Start tracking')frame('p','#tracking').click();
 setInterval(()=>{
 for(const s of ['p','d']){
  const t=frame(s,'#status')?.textContent;
  $(s+'s').textContent=ready(s)?'Connected · DTLS-SRTP':t==='Ready'?'Call ended':t||'Connecting';
 }
 },800)
}
run().catch(()=>say('The demo could not finish connecting. Select Restart demo to try again.'));
