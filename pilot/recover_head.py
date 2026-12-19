"""Supplement missing right hand near head using MediaPipe Hands."""
from pathlib import Path
import numpy as np
import cv2
import mediapipe as mp
root=Path(__file__).parent
rows=np.load(root/'head.npy')
v=cv2.VideoCapture(str(root/'videos/head.mp4'))
with mp.solutions.hands.Hands(static_image_mode=True,max_num_hands=1,min_detection_confidence=.45) as hands:
    for j,row in enumerate(rows):
        ok,f=v.read()
        assert ok
        if row[1] or not row[2]: continue
        frame=cv2.copyMakeBorder(f[:,56:200],36,0,18,18,cv2.BORDER_CONSTANT,value=(145,145,145))
        wrist=row[4:].reshape(83,3)[50,:2]
        if wrist[1]>.65: continue
        for side in (112,180,82):
            x,y=np.clip((wrist*180).astype(int)-side//2,0,180-side)
            view=cv2.resize(frame[y:y+side,x:x+side],(384,384),interpolation=cv2.INTER_CUBIC)
            result=hands.process(cv2.cvtColor(view,cv2.COLOR_BGR2RGB))
            if result.multi_hand_landmarks:
                pts=np.array([[(x+p.x*side)/180,(y+p.y*side)/180,p.z*side/180] for p in result.multi_hand_landmarks[0].landmark])
                if np.linalg.norm(pts[0,:2]-wrist)<.14:
                    print(j,pts[[0,8],:2].round(2).ravel())
                    row[1]=1
                    row[67:130]=pts.ravel()
                    break
print(rows[:,:4].sum(0))
np.save(root/'head_recovered.npy',rows)
