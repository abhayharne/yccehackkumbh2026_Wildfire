"""One ordered feature layout shared with the browser."""
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / 'web/vendor/holistic_landmarker.task'
LAYOUT = json.loads((ROOT / 'web/src/layout.json').read_text(encoding='utf-8-sig'))
GROUPS = [('leftHand','left_hand_landmarks'), ('rightHand','right_hand_landmarks'),
          ('pose','pose_landmarks'), ('face','face_landmarks')]
WIDTH = 4+3*sum(len(LAYOUT[group]) for group,_ in GROUPS)


def features(result):
    row = np.zeros(WIDTH,dtype='<f4')
    offset = 4
    for i,(group,attr) in enumerate(GROUPS):
        points = getattr(result,attr,None)
        ids = LAYOUT[group]
        if points and isinstance(points[0],(list,tuple)):
            points = points[0]
        if points and len(points)>max(ids):
            values = np.asarray([(points[j].x,points[j].y,points[j].z) for j in ids],dtype='<f4')
            if np.isfinite(values).all():
                row[i] = 1
                row[offset:offset+3*len(ids)] = values.ravel()
        offset += 3*len(ids)
    return row


class Detector:
    def __init__(self):
        if not MODEL.exists():
            raise SystemExit('Run python setup_tracking.py before recording or extracting.')
        import mediapipe as mp
        self.mp = mp
        vision = mp.tasks.vision
        options = vision.HolisticLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(MODEL)),
            running_mode=vision.RunningMode.VIDEO)
        self.detector = vision.HolisticLandmarker.create_from_options(options)
        self.last = -1

    def __call__(self, bgr, ms):
        self.last = max(self.last+1,round(ms))
        image = self.mp.Image(image_format=self.mp.ImageFormat.SRGB,
                              data=np.ascontiguousarray(bgr[:,:,::-1]))
        return features(self.detector.detect_for_video(image,self.last))

    def close(self):
        self.detector.close()


def validate(rows):
    rows = np.asarray(rows,dtype='<f4')
    if rows.ndim!=2 or rows.shape[1]!=WIDTH or len(rows)<8 or not np.isfinite(rows).all():
        raise ValueError('Too few frames or invalid coordinates')
    if not np.isin(rows[:,:4],[0,1]).all():
        raise ValueError('Invalid visibility flags')
    if rows[:,2].mean()<0.5 or rows[:,:2].any(axis=1).mean()<0.25:
        raise ValueError('Keep upper body and hands in frame')
    return rows


def save(path, rows):
    rows = validate(rows)
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('xb') as handle:
        np.save(handle,rows,allow_pickle=False)
    return path
