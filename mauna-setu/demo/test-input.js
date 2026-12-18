// Test cards with a silent audio track. Never request hardware devices.
export async function demoStream(role){
 const canvas=document.createElement('canvas');
 canvas.width=800;canvas.height=450;
 const ctx=canvas.getContext('2d');
 const patient=role==='patient';
 const start=performance.now();
 const stream=canvas.captureStream(20);
 const audio=new AudioContext();
 stream.addTrack(audio.createMediaStreamDestination().stream.getAudioTracks()[0]);
 function paint(){
  const t=(performance.now()-start)/1000;
  const g=ctx.createLinearGradient(0,0,800,450);
  g.addColorStop(0,patient?'#0e4954':'#2c336a');
  g.addColorStop(1,patient?'#08766b':'#394880');
  ctx.fillStyle=g;ctx.fillRect(0,0,800,450);
  const accent=patient?'#7be5c7':'#b9caff';
  ctx.strokeStyle='#ffffff24';ctx.lineWidth=2;
  for(let j=0;j<3;j++){
    ctx.beginPath();ctx.arc(400,168,99+(t*12+j*25)%75,0,Math.PI*2);ctx.stroke();
  }
  ctx.beginPath();ctx.arc(400,168,92,0,Math.PI*2);ctx.fillStyle=accent;ctx.fill();
  ctx.fillStyle=patient?'#0d504d':'#283461';ctx.font='bold 78px Segoe UI';ctx.textAlign='center';ctx.fillText(patient?'P':'D',400,195);
  ctx.fillStyle='#fff';ctx.font='600 34px Segoe UI';ctx.fillText(patient?'Patient':'Doctor',400,319);
  ctx.fillStyle=accent;ctx.font='22px Segoe UI';ctx.fillText('Test video  ·  '+String(Math.floor(t/60)).padStart(2,'0')+':'+String(Math.floor(t%60)).padStart(2,'0'),400,356);
  ctx.fillStyle='#ffffff44';ctx.fillRect(295,385,210,5);ctx.fillStyle=accent;ctx.fillRect(295,385,210*(t%5)/5,5);
 }
 paint();
 const id=setInterval(()=>{if(stream.getVideoTracks()[0].readyState==='ended'){clearInterval(id);audio.close()}else paint()},65);
 return stream;
}
// Synthetic hand and body landmarks in the same wire format as holistic.js.
export function sampleMovement(onFrame){
 const id=setInterval(()=>{
  const t=performance.now()/1000;
  const f=new Float32Array(7+3*(21+21+11+30));
  f.set([1,performance.now(),16/9,1,1,1,0]);
  const put=(i,x,y)=>f.set([x,y,0],7+3*i);
  const a=Math.sin(t*3)*0.32, x=.26+.078*Math.sin(t*3),y=.35+.02*Math.sin(t*3);
  const pose=[[.5,.19],[.45,.22],[.55,.22],[.394,.368],[.606,.368],[.31,.638],[.686,.638],[x,y],[.56,.59],[.42,.935],[.58,.935]];
  pose.forEach(([x,y],i)=>put(42+i,x,y));
  for(const side of [0,1]){
   const [u,v]=pose[7+side], theta=side?-1.32:a;
   const pos=(i,dx,dy)=>put(side*21+i,u+.5625*(dx*Math.cos(theta)-dy*Math.sin(theta)),v+dy*Math.cos(theta)+dx*Math.sin(theta));
   pos(0,0,0);
   for(let j=0;j<5;j++){
    const first=[.045,.041,.005,-.031,-.062][j],rise=[-.032,-.107,-.12,-.106,-.085][j];
    for(let k=0;k<4;k++)pos(1+j*4+k,first+[.02,.006,.001,-.004,-.012][j]*k,rise-k*[.021,.033,.038,.031,.024][j]);
   }
  }
  onFrame(f);
 },75);
 return ()=>clearInterval(id);
}