"""Heuristic motion cues, expressed in shoulder widths. Never certify intent."""
from collections import deque
from math import dist
from statistics import median


def reversals(values, threshold):
    direction = turns = 0
    peak = values[0]
    for value in values[1:]:
        delta = value-peak
        if direction*delta>0:
            peak = value
        elif abs(delta)>=threshold:
            turns += int(direction!=0)
            direction = 1 if delta>0 else -1
            peak = value
    return turns


def thumb_up(hand):
    size = dist(hand[0],hand[9])
    if size<.04 or hand[4][1] > min(hand[i][1] for i in (8,12,16,20))-.40*size:
        return False
    return (hand[4][1]<hand[3][1]<hand[2][1] and
            all(dist(hand[i],hand[0])<dist(hand[i-2],hand[0]) for i in (8,12,16,20)))


def region(points,flags):
    # The v1 layout has no knee or back landmarks. Never infer those by proximity.
    anchors = [('HEAD',points[42],.18),('EAR',points[43],.12),('EAR',points[44],.12)]
    if flags[3]:
        anchors += [('EYE',points[64],.075),('EYE',points[68],.075)]
    hips = tuple((a+b)/2 for a,b in zip(points[51],points[52]))
    anchors.append(('THROAT',(0,-.10),.11))
    if .45<hips[1]<2.5:
        anchors.extend([('CHEST',(hips[0]*.28,hips[1]*.28),.19),
                        ('STOMACH',(hips[0]*.72,hips[1]*.72),.21)])
    found = set()
    for i in (0,1):
        if flags[i]:
            tip = points[i*21+8]
            matches = [(dist(tip,center),name) for name,center,r in anchors if dist(tip,center)<r]
            if matches:
                found.add(min(matches)[1])
    return next(iter(found)) if len(found)==1 else None


class CueDetector:
    def __init__(self):
        self.baseline = None
        self.samples = []
        self.last = None
        self.reset_motion()

    def reset_motion(self):
        self.nose = deque(maxlen=180)
        self.holds = {}

    def held(self,label,present,now,delay):
        if not present:
            self.holds.pop(label,None)
            return False
        return now-self.holds.setdefault(label,now)>=delay

    def feed(self,now,row,aspect=1.0):
        if self.last is not None and now<=self.last:
            return set(),None
        if self.last is not None and now-self.last>350:
            self.reset_motion()
            self.samples.clear()
        self.last = now
        flags = row[:4]
        raw = [(row[i]*aspect,row[i+1]) for i in range(4,253,3)]
        width = dist(raw[45],raw[46])
        if not flags[2] or width<.025*aspect:
            self.reset_motion()
            self.samples.clear()
            return set(),None
        x,y = [(a+b)/2 for a,b in zip(raw[45],raw[46])]
        p = [((a-x)/width,(b-y)/width) for a,b in raw]
        cues = set()
        if flags[3]:
            face = p[53:]
            self.nose.append((now,*face[18]))
            while self.nose[0][0]<now-1500:
                self.nose.popleft()
            if now-self.nose[0][0]>=350:
                xs,ys = zip(*(pair[1:] for pair in self.nose))
                dx,dy = max(xs)-min(xs), max(ys)-min(ys)
                if dx>dy*1.4 and reversals(xs,.065)>=3:
                    cues.add('NEG')
                if dy>dx*1.4 and reversals(ys,.055)>=2:
                    cues.add('NOD')
            # Face height proxy from brow line to chin. Average both eyes.
            brow = (face[2][1]+face[7][1])/2
            eyes = sum(face[j][1] for j in (11,13,15,17))/4
            height = face[19][1]-brow
            ratio = (eyes-brow)/height if height>.08 else 0
            valid = .02<ratio<.5
            if self.baseline is None:
                if valid:
                    self.samples.append((now,ratio))
                    if now-self.samples[0][0]>=3000 and len(self.samples)>=12:
                        self.baseline = median(v for _,v in self.samples)
                        self.samples.clear()
                else:
                    self.samples.clear()
            if self.held('brows',bool(valid and self.baseline and ratio>1.15*self.baseline),now,200):
                cues.add('QUESTION')
        else:
            self.samples.clear()
            self.nose.clear()
            self.holds.pop('brows',None)
        if any([self.held(('thumb',i),flags[i] and thumb_up(p[i*21:i*21+21]),now,450)
                for i in (0,1)]):
            cues.add('THUMB')
        near = region(p,flags)
        for key in list(self.holds):
            if isinstance(key,tuple) and key[0]=='touch' and key[1]!=near:
                del self.holds[key]
        return cues, near if near and self.held(('touch',near),True,now,250) else None
