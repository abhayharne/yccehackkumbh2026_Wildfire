const hand = [[0,1,2,3,4],[0,5,6,7,8],[5,9,10,11,12],[9,13,14,15,16],[13,17,18,19,20],[17,0]];
const pose = [[1,0,2],[3,4,10,9,3],[7,5,3],[4,6,8]];
const face = [[0,1,2,3,4],[5,6,7,8,9],[10,11,12,13,10],[14,15,16,17,14],[20,21,22,23,24,25,26,27,20],[28,29]];
export function render(canvas,f) {
  const ctx = canvas.getContext('2d');
  ctx.clearRect(0,0,canvas.width,canvas.height);
  if (!f) return;
  const w = Math.min(canvas.width,canvas.height*f[2]), h=w/f[2];
  const xy = index => {
    const i=7+index*3;
    return [(canvas.width-w)/2+f[i]*w,(canvas.height-h)/2+f[i+1]*h];
  };
  function group(base,n,chains,color,r) {
    ctx.strokeStyle=color;
    ctx.fillStyle=color;
    ctx.lineWidth=r;
    for (const chain of chains) {
      ctx.beginPath();
      ctx.moveTo(...xy(base+chain[0]));
      for (const i of chain.slice(1)) ctx.lineTo(...xy(base+i));
      ctx.stroke();
    }
    for(let i=0;i<n;i++) {
      ctx.beginPath();
      ctx.arc(...xy(base+i),r*1.4,0,Math.PI*2);
      ctx.fill();
    }
  }
  if(f[5]) group(42,11,pose,'#b9deeb',4);
  if(f[6]) group(53,30,face,'#fff',1.8);
  if(f[3]) group(0,21,hand,'#46efc7',3);
  if(f[4]) group(21,21,hand,'#ffca76',3);
}
