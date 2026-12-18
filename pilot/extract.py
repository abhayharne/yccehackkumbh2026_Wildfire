from pathlib import Path
import cv2
import numpy as np
from training.landmarks import Detector,validate
import training.landmarks as lm
import sys
if len(sys.argv)>1:
    lm.MODEL=Path(sys.argv[1])
from mediapipe.tasks.python.vision import holistic_landmarker as holistic
from types import SimpleNamespace

# MediaPipe 0.10.21 calls native get_proto even on empty hand packets.
# Only request the image landmarks used by MAUNA and preserve missing groups.
def unpack_landmarks(packets):
    result = SimpleNamespace()
    for _, name in lm.GROUPS:
        key = getattr(holistic, '_' + name.upper() + '_STREAM_NAME')
        packet = packets[key]
        points = [] if packet.is_empty() else holistic.packet_getter.get_proto(packet).landmark
        setattr(result,name,points)
    return result
holistic._build_landmarker_result = unpack_landmarks
out=Path(__file__).parent
for clip in sorted((out/'videos').glob('*.mp4')):
    if (out/(clip.stem+".npy")).exists(): continue
    capture=cv2.VideoCapture(str(clip))
    detector=Detector()
    rows=[]
    try:
        while True:
            ok,frame=capture.read()
            if not ok: break
            height,width=frame.shape[:2]
            left=(width-height)//2
            frame=frame[:,left:left+height]
            if clip.stem=='head':
                frame=cv2.copyMakeBorder(frame,36,0,18,18,cv2.BORDER_CONSTANT,value=(145,145,145))
            frame=cv2.resize(frame,(512,512),interpolation=cv2.INTER_CUBIC)
            rows.append(detector(frame,len(rows)*1000/capture.get(5)))
        assert len(rows)==int(capture.get(7))
    finally:
        capture.release()
        detector.close()
    a=np.array(rows)
    print(clip.stem,len(a),a[:,:4].sum(0), ''.join('LRB'[int(l+2*r)-1] if l+r else '-' for l,r in a[:,:2]),flush=True)
    np.save(out/clip.stem,a)
