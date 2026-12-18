const layout = await (await fetch('/src/layout.json')).json();
const groups = ['leftHand', 'rightHand', 'pose', 'face'];
export const words = 7 + 3 * groups.reduce((sum,k)=>sum+layout[k].length,0);

export function pack(result, timestamp, aspect) {
  const frame = new Float32Array(words);
  frame.set([layout.version, timestamp, aspect]);
  let offset = 7;
  groups.forEach((key,i)=>{
    const points = result[key+'Landmarks']?.[0];
    const valid = layout[key].every(id=>{
      const p = points?.[id];
      return p && [p.x,p.y,p.z].every(Number.isFinite);
    });
    if (valid) {
      frame[3+i] = 1;
      for (const id of layout[key]) {
        const {x,y,z} = points[id];
        frame.set([x,y,z],offset);
        offset += 3;
      }
    } else offset += 3*layout[key].length;
  });
  return frame;
}

export function unpack(data) {
  if (!(data instanceof ArrayBuffer) || data.byteLength !== words*4) return null;
  const f = new Float32Array(data);
  if (f[0] !== layout.version || f[1]<0 || f[2]<0.1 || f[2]>10 ||
      !f.every(Number.isFinite) || !f.subarray(3,7).every(x=>x===0 || x===1)) return null;
  return f;
}

export async function openDetector() {
  const {FilesetResolver,HolisticLandmarker} = await import('/vendor/vision_bundle.mjs');
  const files = await FilesetResolver.forVisionTasks('/vendor/wasm');
  return HolisticLandmarker.createFromOptions(files,{
    baseOptions:{modelAssetPath:'/vendor/holistic_landmarker.task',delegate:'CPU'},
    runningMode:'VIDEO'
  });
}

// Only request another decoded frame after finishing this one. Never queue old frames.
export function observe(detector,video,onFrame,onError) {
  let active = true, handle, last = -1;
  function tick(now) {
    if (!active) return;
    try {
      if (video.readyState>=2 && video.videoHeight && now>last) {
        last = now;
        detector.detectForVideo(video, now, r=>onFrame(pack(r,now,video.videoWidth/video.videoHeight)));
      }
      if (active) handle = video.requestVideoFrameCallback(tick);
    } catch (error) { onError(error); }
  }
  handle = video.requestVideoFrameCallback(tick);
  return () => {
    active = false;
    video.cancelVideoFrameCallback(handle);
    detector.close();
  };
}
