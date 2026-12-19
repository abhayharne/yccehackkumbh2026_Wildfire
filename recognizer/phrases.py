"""Private, streaming clinical phrase capture for the local ISL500 ranker."""
import asyncio
import os
import json
import secrets

import numpy as np
from websockets.exceptions import ConnectionClosed

from training.local_hands import scores
from training.train_phrases import MODEL, embed
from .nonmanual import CueDetector
from .reference import ReferenceMatcher
from .grammar import BODY, build
from .safety import Review, word
from .server import PACKET, decode

BREAK_MS = 260               # Hands out of view this long: the sign is over
REST_MS = 350                # Hands lowered and still this long: the sign is over
HOLD_MS = 900                # Hands still anywhere this long: the sign is over
END_MS = 700                 # No new sign this long after the last one: the sentence is over
LOW = .72                    # Wrists below this share of the frame height count as lowered
STILL = .03                  # Largest fingertip or wrist travel (frame widths) that still counts as still
MAX_SIGNS = 5
MAX_SEGMENT_MS = 6000        # Bounds the window search, so one read never stalls the frame stream
KEYS = [0,4,8,12,16,20]      # Wrist and fingertips
REFERENCE_MS = (400, 4500)   # A segment of plausible single-sign length is compared with the videos
REFERENCE_SCORE = .95        # Evidence given to a reference-video match (a policy band, not a probability)


class PhraseModel:
    """Reference videos first (recognizer/reference.py), then the dataset-trained ranker."""
    def __init__(self, path=MODEL, reference=None):
        # Default: the dataset-trained ranker only. Set MAUNA_REFERENCE=1 to try the patient videos first.
        if reference is None:
            reference = os.environ.get('MAUNA_REFERENCE') == '1'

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
                try:
                    vectors.append(embed(raw[start:end]))
                except ValueError:      # Too few usable hand frames in this window
                    continue
                windows.append((start,end,ms))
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
            item.update(top=round(top,3),ms=float(ms),at=float(times[start]-times[0]))
            if path and path[-1][1]['gloss']==item['gloss'] and not weak:
                path = path[:-1]+[max(path[-1],(top,item),key=lambda pair:pair[0])]
            else:
                path = path+[(top,item)]
            best[end] = total,path
        return [w for _,w in best.get(n,(0.,[]))[1]]


def sentence(words, cues=()):
    """English for the doctor, with no patient confirmation. Unrecognised signs are left out."""
    labels = [w['gloss'] for w in words if w['gloss']!='UNKNOWN']
    if not labels:
        return None, None
    cues = set(cues).intersection({'NEG','QUESTION','NOD'})
    text = build(labels,cues)
    if not text:
        # No sentence template fits: say the signs in order rather than dropping the message.
        text = ' '.join(labels).replace('-',' ').capitalize()+('?' if 'QUESTION' in cues else '.')
        if 'NEG' in cues:
            text += ' (with a head shake: no)'
    negative = 'NEG' in cues or labels[-1] in ('NEG','NO')
    location = next((x for x in labels if x in BODY),None) if 'PAIN' in labels and not negative else None
    return text, location


class PhraseCapture:
    """Cuts live landmarks into signs and sentences.

    A sign ends when the hands leave the frame, come to rest lowered, or stop moving anywhere.
    live=True sends each sign as it ends and the sentence shortly after, with no review step.
    """
    def __init__(self, model, live=False):
        self.model = model
        self.live = live
        self.detector = CueDetector()
        self.last = -1
        self.reset()

    def reset(self, resting=False):
        self.frames = []
        self.words = []
        self.pre = []
        self.signals = set()
        self.seen = self.start = self.preview = self.ended = None
        self.rested = False
        if not resting:
            # Hands still in view after a sentence stay "at rest" until they move again.
            self.anchor = None
            self.wait = self.retract = False
        self.id = secrets.token_hex(8)
        self.detector.reset_motion()

    def status(self, message, extra=()):
        return dict(type='wordStatus',message=message,active=self.start is not None,live=self.live,
                    trail=[w['gloss'] for w in [*self.words,*extra]])

    def message(self, final):
        text, location = sentence(self.words,self.signals)
        if not text:
            return None
        if not final:
            text = ' '.join(w['gloss'] for w in self.words if w['gloss']!='UNKNOWN').replace('-',' ').capitalize()+'…'
        return dict(type='live',id=self.id,final=final,text=text,location=location if final else None,
                    words=[dict(gloss=w['gloss']) for w in self.words],cues=sorted(self.signals))

    def flush(self):
        if self.frames:
            frames, self.frames = self.frames, []
            candidates = self.model.read(frames)
            if not candidates:
                # Ignore a brief tracking flicker, but never silently drop a
                # sustained unrecognised sign from a medical statement.
                if frames[-1][0]-frames[0][0]>=220:
                    candidates = [word('UNKNOWN',0.)]
            for item in candidates:
                if self.live and 'top' in item:
                    # With no review step, a faint or very brief match (usually the hands settling)
                    # is left out. Measured on recorded clips: keeps 97% of real signs, halves false ones.
                    need = .5 if self.words else .35
                    if item['top']<need or (item['ms']<450 and item['top']<.6):
                        item = word('UNKNOWN',0.)
                # A sign held or repeated across a pause is still one sign.
                if not self.words or item['gloss']=='UNKNOWN' or item['gloss']!=self.words[-1]['gloss']:
                    self.words.append(item)

    def finish(self,review=None):
        self.flush()
        if self.live:
            event = self.message(True)
            unknown = bool(self.words)
            self.reset(resting=True)
            return event or self.status('Sign not recognised. Please sign it again.' if unknown
                                        else 'Ready. Sign when you like.')
        words, signals = self.words, self.signals
        self.reset()
        if not words:
            return self.status('Too few frames. Sign more slowly and try again.')
        if len(words)>MAX_SIGNS:
            return self.status('Too many signs. Please repeat in shorter phrases.')
        return review.start(words, signals)

    def still(self, t, hands, shown):
        """Milliseconds since the hands last moved."""
        points = hands[:,KEYS,:2]
        if self.anchor is not None and (self.anchor[2]==shown).all():
            moved = np.abs(points-self.anchor[1])[shown].max() if shown.any() else 0.
            if moved < STILL:
                return t-self.anchor[0]
        self.anchor = (t,points,shown)
        return 0.

    def close(self, t, lowered, resting):
        """End the current sign. Returns the event for the patient page."""
        frames = self.frames
        if resting:
            # Keep a short hold, since some signs are a held handshape, but not the idle time.
            limit = self.anchor[0]+(120 if lowered else 300)
            frames = [f for f in frames if f[0]<=limit] or frames[:1]
        keys = np.stack([f[1][:,KEYS,:2] for f in frames])
        wrists = keys[:,:,0]
        shown = np.abs(wrists).sum(2)>0
        travel = max((np.ptp(keys[shown[:,i],i],axis=0).max() for i in (0,1) if shown[:,i].any()),default=0.)
        ms = frames[-1][0]-frames[0][0]
        ys = [wrists[shown[:,i],i,1] for i in (0,1) if shown[:,i].any()]
        # After a held sign the next movement may only be the hands going down. That is not a sign.
        lowering = (self.retract and (lowered or not resting) and ms<1500 and
                    all(y[-1]-y[0]>.08 and y[0]-y.min()<.04 for y in ys))
        # Hands that barely moved before or after resting were shifting, not signing.
        fidget = (self.rested or resting) and travel<.06
        self.retract = resting and not lowered
        self.wait = resting
        if lowering or fidget:
            self.frames = []
            if self.ended is None:
                self.ended = t
            if not self.words:
                return self.finish()
            return
        # The sentence timer runs from when the hands stopped, not from when that was noticed.
        self.ended = t-300 if resting and not lowered else t
        self.frames = frames
        self.flush()
        if not self.live:
            return self.status('Continue signing or keep both hands down to finish.')
        if len(self.words)>=MAX_SIGNS:
            return self.finish()
        return self.message(False) or self.status('Reading your signs…')

    def feed(self, packet, review=None):
        t, row = decode(packet)
        if t <= self.last:
            return
        gap = self.start is not None and t-self.last > 1200
        self.last = t
        if gap or (not self.live and self.start is not None and t-self.start > 15000):
            self.reset()
            return self.status('Capture interrupted. Please repeat the whole phrase.')
        cues,_ = self.detector.feed(t,row,PACKET.unpack(packet)[2])
        hands = np.asarray(row[4:130],dtype=np.float32).reshape(2,21,3)
        hands *= np.asarray(row[:2],dtype=np.float32)[:,None,None]
        shown = np.array([bool(row[i] and hands[i,0,1]<.96 and hands[i].any()) for i in range(2)])
        visible = bool(shown.any())
        idle = self.still(t,hands,shown) if visible else 0.
        if not visible:
            self.anchor = None
        lowered = visible and bool((hands[shown,0,1]>LOW).all())
        frame = (t,hands,np.asarray(row,dtype=np.float32))

        if not self.frames:
            # Between signs: finish the sentence, or begin the next sign.
            if self.ended is not None and t-self.ended >= END_MS:
                return self.finish(review)
            if not visible:
                self.wait = False
                self.pre = []
                return
            if self.wait and idle:
                self.pre = (self.pre+[frame])[-4:]     # Resting hands: wait for them to move
                return
            if self.start is None:
                self.start = t
            self.preview = t
            self.rested = self.wait
            self.frames = [f for f in self.pre if t-f[0]<=200]+[frame]
            self.pre = []
            self.wait = False
            self.ended = None
            self.seen = t
            self.signals.update(cues)
            return self.status('Signing…' if self.live else 'Signing… Lower both hands for 1.1 seconds to finish.')

        if visible:
            self.seen = t
            self.frames.append(frame)
            self.signals.update(cues)
            resting = idle >= (REST_MS if lowered else HOLD_MS)
            if resting or t-self.frames[0][0] >= MAX_SEGMENT_MS:
                return self.close(t,lowered,resting)
            if t-self.preview>=650 and t-self.frames[0][0]<=3300:
                self.preview = t
                return self.status('Reading signs…',self.model.read(self.frames))
        elif t-self.seen >= BREAK_MS:
            return self.close(self.seen,False,False)
        elif t-self.seen < BREAK_MS:
            self.signals.update(cues)


async def receive_phrases(ws,model,live=None):
    # Live by default: recognised signs go straight to the doctor. MAUNA_CONFIRM=1 restores the review step.
    if live is None:
        live = os.environ.get('MAUNA_CONFIRM') != '1'
    capture, review = PhraseCapture(model,live), Review()
    async def send(event):
        if event:
            if event['type']=='draft':
                event.update(phraseTest=True,gestureAllowed=False)
            await ws.send(json.dumps(event,allow_nan=False))

    async def ready():
        await send(capture.status(f'{len(model.labels)} signs loaded. '+
                                  ('Sign when you like. No confirmation needed.' if live else 'Ready for a new phrase.')))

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
