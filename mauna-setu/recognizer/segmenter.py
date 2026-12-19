"""Patient-side isolated-sign candidates, bounded motion segments and phrase boundaries."""
import json

import numpy as np

from .normalize import canonical, normalize, FEATURES, FRAMES


class Classifier:
    def __init__(self,path,*,allow_synthetic=False):
        import onnxruntime as ort
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        self.engine = ort.InferenceSession(str(path),opts,providers=['CPUExecutionProvider'])
        meta = json.loads(self.engine.get_modelmeta().custom_metadata_map['mauna'])
        if meta['version']!=1 or self.engine.get_inputs()[0].shape[1:] != [FRAMES,FEATURES]:
            raise ValueError('Unsupported landmark layout')
        if meta['synthetic'] and not allow_synthetic:
            raise ValueError('Synthetic test models cannot be used for live signing')
        self.labels = meta['labels']
        if len(self.labels)!=self.engine.get_outputs()[0].shape[-1]:
            raise ValueError('Class count mismatch')

    def ranked(self,rows):
        x = normalize(rows)[None]
        scores = self.engine.run(['probabilities'],{'features':x})[0][0]
        if not np.isfinite(scores).all():
            raise ValueError('Nonfinite predictions')
        return [(self.labels[i],float(scores[i])) for i in np.argsort(-scores)[:3]]

    def __call__(self,rows):
        return self.ranked(rows)[0]


REST_MS = 600     # both hands must stay low this long before a phrase is complete


class Segmenter:
    def __init__(self, classify, threshold=.55):
        self.classify = classify
        self.threshold = threshold
        self.rest_ms = REST_MS
        self.reset()

    def reset(self):
        self.prev = self.time = self.rest = self.dip = None
        self.clip = []
        self.words = []
        self.windows = []
        self.pre = []

    def score(self,rows):
        try:
            options = (self.classify.ranked(rows) if hasattr(self.classify,'ranked')
                       else [self.classify(rows)])
            name,score = options[0]
        except ValueError:
            return None
        return (name if score>=self.threshold else 'UNKNOWN',score,options)

    def finish(self):
        if len(self.clip)>=8:
            full = self.score(self.clip)
            if len(self.windows)>=4:
                # Repeated window winners can separate flowing signs without a pause.
                runs = []
                for candidate in self.windows:
                    if not runs or candidate[0]!=runs[-1][-1][0]:
                        runs.append([])
                    runs[-1].append(candidate)
                stable = [max(run,key=lambda c:c[1]) for run in runs if len(run)>=2]
            else:
                stable = []
            if len(stable)>1:
                self.words.extend(stable)
            else:
                candidates = self.windows+([full] if full else [])
                if candidates:
                    self.words.append(max(candidates,key=lambda c:c[1]))
        self.clip,self.windows,self.dip = [],[],None

    def feed(self,timestamp,row):
        if self.time is not None and timestamp<=self.time:
            return None
        if self.time is not None and timestamp-self.time>750:
            self.reset()
        flags,points = canonical(np.asarray(row)[None])
        f,p = flags[0],points[0]
        if not f[2]:
            self.prev = None
            self.rest = self.dip = None
            return None
        dt = max(.01,(timestamp-self.time)/1000) if self.time is not None else .05
        self.time = timestamp
        speeds = []
        if self.prev is not None:
            old_flags,old_points = self.prev
            for hand in (0,1):
                if f[hand] and old_flags[hand]:
                    ids = np.array([0,4,8,12,16,20])+hand*21
                    speeds.extend(np.linalg.norm(p[ids,:2]-old_points[ids,:2],axis=1)/dt)
        self.prev = (f,p)
        energy = float(np.mean(speeds)) if speeds else 0.
        chest = max(.3,.4*float(p[51:53,1].mean()))
        down = all(p[21*i if f[i] else 49+i,1]>chest for i in (0,1))
        if down:
            if self.rest is None:
                self.rest = timestamp
                self.finish()
                self.pre = []
            if timestamp-self.rest>=REST_MS and self.words:
                phrase = self.words
                # How long the hands had been down. Latency is counted from when they dropped.
                self.rest_ms = timestamp-self.rest
                self.reset()
                return phrase
            return None
        self.rest = None
        if len(self.words)>=24:
            self.reset()
            return None
        if not self.clip and energy>=.38:
            self.clip = self.pre.copy()
        self.pre = (self.pre+[row])[-4:]
        if self.clip:
            self.clip.append(row)
            if len(self.clip)>=FRAMES and (len(self.clip)-FRAMES)%8==0:
                candidate = self.score(self.clip[-FRAMES:])
                if candidate:
                    self.windows.append(candidate)
            if energy<.15:
                if self.dip is None:
                    self.dip = timestamp
                elif timestamp-self.dip>=160 and len(self.clip)>=8:
                    self.finish()
            else:
                self.dip = None
            if len(self.clip)>=192:
                self.finish()
        return None
