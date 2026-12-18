// Synthetic points only. Never served by the application.
export const FilesetResolver={forVisionTasks:async()=>({})};
export const HolisticLandmarker={createFromOptions:async()=>({
  close(){},
  detectForVideo(video,t,done){
    const points = count=>[Array.from({length:count},(_,i)=>({
      x:0.5+Math.sin(t/320+i)*0.15, y:0.45+Math.cos(i)*0.1,z:0.01
    }))];
    done({leftHandLandmarks:points(21),rightHandLandmarks:points(21),
          poseLandmarks:points(33),faceLandmarks:points(478)});
  }
})};
