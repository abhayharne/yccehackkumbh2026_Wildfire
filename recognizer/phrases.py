"""Private, streaming clinical phrase capture for the local ISL500 ranker."""
import asyncio
import json

import numpy as np
from websockets.exceptions import ConnectionClosed

from training.local_hands import scores
from training.train_phrases import MODEL, embed
from .nonmanual import CueDetector
from .reference import ReferenceMatcher
from .safety import Review, word
from .server import PACKET, decode

BREAK_MS = 260
END_MS = 1100
MAX_SIGNS = 5
REFERENCE_MS = (400, 4500)   # A segment of plausible single-sign length is compared with the videos
REFERENCE_SCORE = .95        # Evidence given to a reference-video match (a policy band, not a probability)


class PhraseModel:
    """Reference videos first (recognizer/reference.py), then the dataset-trained ranker."""
    def __init__(self, path=MODEL, reference=True):
        with np.load(path,allow_pickle=False) as data:
            self.model = {k:data[k] for k in ('labels','x','width','weights')}
        self.dataset_labels = [str(x) for x in self.model['labels']]
        self.reference = ReferenceMatcher() if reference else None
        if self.reference is not None and not self.reference.ready:
            self.reference = None
        extra = [x for x in (self.reference.names if self.reference else []) if x not in self.dataset_labels]
        self.labels = self.dataset_labels+extra
        self.cache = {}

    def read(self, frames):
        """One segment of signing (hands up to hands down). Reference videos first, then the dataset model."""
        if self.reference is not None and len(frames[0]) > 2:
            ms = frames[-1][0]-frames[0][0]
            if REFERENCE_MS[0] <= ms <= REFERENCE_MS[1]:
                key = (float(frames[0][0]), float(frames[-1][0]), len(frames))
                if key not in self.cache:
                    if len(self.cache) > 2000:
                        self.cache.clear()
                    self.cache[key] = self.reference.match(np.stack([f[2] for f in frames]))
                hit = self.cache[key]
                if hit:
                    label, _, ranked = hit
                    # Scores show the order of evidence only. They are not probabilities.
                    options = [(label, REFERENCE_SCORE)]+[(n, round(max(0., .5-d/10), 3)) for n, d in ranked[1:3]]
                    item = word(label, .85, options)
                    item['source'] = 'reference video'
                    return [item]
        return self.split(frames)

    def split(self, frames):
        """Find high-scoring adjacent windows, without consulting sentence templates."""
        times = np.array([f[0] for f in frames])
        raw = np.stack([f[1] for f in frames])
        n = len(raw)
        if n < 5 or times[-1]-times[0] < 220:
            return []
        cuts = [0]
        for i in range(1,n):
            if times[i]-times[cuts[-1]] >= 160:
                cuts.append(i)
        cuts.append(n)
        windows, vectors = [], []
        for end in cuts[1:]:
            for start in cuts:
                if end-start < 5:
                    break
                ms = times[end-1]-times[start]
                if ms > 3300 or ms < 220:
                    continue
                windows.append((start,end,ms))
                vectors.append(embed(raw[start:end]))
        if not vectors:
            return []
        values = scores(self.model,np.stack(vectors))
        if not np.isfinite(values).all():
            raise ValueError('Invalid segment scores')
        # A new boundary costs evidence. Short windows and long static holds
        # should not accumulate multiple copies of the same sign.
        best = {0:(0.,[])}
        for (start,end,ms), row in zip(windows,values):
            if start not in best:
                continue
            rank = np.argsort(-row)[:3]
            top = float(row[rank[0]])
            margin = top-float(row[rank[1]])
            options = [(self.dataset_labels[i],float(row[i])) for i in rank]
            merit = top * (ms+400)/1500 - .28 - max(0,500-ms)/1800
            prior, path = best[start]
            total = prior+merit
            if end in best and best[end][0]>=total:
                continue
            # Raw kernel scores are not probabilities. Map evidence to policy
            # bands for Review. Never display these as calibrated percentages.
            weak = top < .22 or margin < .045
            strong = top >= .78 and margin >= .50
            band = .30 if weak else .85 if strong else .65
            item = word('UNKNOWN' if weak else options[0][0],band,options)
            if path and path[-1][1]['gloss']==item['gloss'] and not weak:
                path = path[:-1]+[max(path[-1],(top,item),key=lambda pair:pair[0])]
            else:
                path = path+[(top,item)]
            best[end] = total,path
        return [w for _,w in best.get(n,(0.,[]))[1]]


class PhraseCapture:
    def __init__(self, model):
        self.model = model
        self.detector = CueDetector()
        self.last = -1
        self.reset()

    def reset(self):
        self.frames = []
        self.words = []
        self.signals = set()
        self.seen = self.start = self.preview = None
        self.detector.reset_motion()

    def status(self, message, extra=()):
        return dict(type='wordStatus',message=message,active=self.start is not None,
                    trail=[w['gloss'] for w in [*self.words,*extra]])

    def flush(self):
        if self.frames:
            candidates = self.model.read(self.frames)
            if not candidates:
                # Ignore a brief tracking flicker, but never silently drop a
                # sustained unrecognised sign from a medical statement.
                if self.frames[-1][0]-self.frames[0][0]>=220:
                    candidates = [word('UNKNOWN',0.)]
            self.words.extend(candidates)
            self.frames = []

    def finish(self,review):
        self.flush()
        words, signals = self.words, self.signals
        self.reset()
        if not words:
            return self.status('Too few frames. Sign more slowly and try again.')
        if len(words)>MAX_SIGNS:
            return self.status('Too many signs. Please repeat in shorter phrases.')
        return review.start(words, signals)

    def feed(self, packet, review):
        t, row = decode(packet)
        if t <= self.last:
            return
        gap = self.start is not None and t-self.last > 1200
        self.last = t
        if gap or (self.start is not None and t-self.start > 15000):
            self.reset()
            return self.status('Capture interrupted. Please repeat the whole phrase.')
        cues,_ = self.detector.feed(t,row,PACKET.unpack(packet)[2])
        hands = np.asarray(row[4:130],dtype=np.float32).reshape(2,21,3)
        hands *= np.asarray(row[:2],dtype=np.float32)[:,None,None]
        visible = any(row[i] and hands[i,0,1]<.96 and hands[i].any() for i in range(2))
        if self.start is None:
            if not visible:
                return
            self.start = self.preview = t
        if self.seen is not None and t-self.seen >= END_MS:
            return self.finish(review)
        if visible or (self.seen is not None and t-self.seen < BREAK_MS):
            self.signals.update(cues)
        boundary = bool(self.frames) and t-self.seen >= BREAK_MS
        if boundary:
            self.flush()
        if visible:
            self.seen = t
            self.frames.append((t,hands,np.asarray(row,dtype=np.float32)))
            if t==self.start or boundary:
                return self.status('Signing… Lower both hands for 1.1 seconds to finish.')
            if t-self.preview>=650:
                self.preview = t
                return self.status('Reading signs…',self.model.read(self.frames))
        elif boundary:
            return self.status('Continue signing or keep both hands down to finish.')


async def receive_phrases(ws,model):
    capture, review = PhraseCapture(model), Review()
    async def send(event):
        if event:
            if event['type']=='draft':
                event.update(phraseTest=True,gestureAllowed=False)
            await ws.send(json.dumps(event,allow_nan=False))

    async def ready():
        await send(capture.status(f'{len(model.labels)} signs loaded. Ready for a new phrase.'))

    try:
        await ready()
        async for packet in ws:
            if isinstance(packet,str):
                command = json.loads(packet)
                if not isinstance(command,dict):
                    raise ValueError('Invalid command')
                if review.pending:
                    await send(review.handle(command))
                    if not review.pending:
                        capture.reset()
                        await ready()
                elif command.get('type')=='clear':
                    capture.reset()
                    await ready()
                elif command.get('type')=='finish' and capture.start is not None:
                    await send(await asyncio.to_thread(capture.finish,review))
            elif not review.pending:
                await send(await asyncio.to_thread(capture.feed,packet,review))
    except (ValueError,TypeError):
        await ws.close(1007,'Invalid phrase input')
    except ConnectionClosed:
        pass
