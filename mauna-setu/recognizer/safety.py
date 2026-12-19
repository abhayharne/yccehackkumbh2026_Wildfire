"""One outstanding, versioned patient review per local socket."""
import math
import secrets
from .grammar import build, BODY, meanings
from .llm_polish import polish

HIGH = {'MEDICINE','ALLERGY','PAIN','BLEEDING','PREGNANT','BREATHE-DIFFICULT',
        'CHEST','DIABETES','INJECTION','NEG','NO'}
GREETINGS = {'HELLO','THANK-YOU'}


def decision(tokens,confidence,cues=()):
    high = bool(HIGH.intersection(tokens) or 'NEG' in cues)
    if confidence<.55:
        return 'retry'
    if confidence<.80:
        return 'choose' if high else 'confirm'
    return 'confirm' if high else 'auto'


def word(label,score,options=()):
    if not math.isfinite(score) or not 0<=score<=1:
        raise ValueError('Invalid recognition score')
    return dict(gloss=label,score=score,options=[dict(gloss=n,score=p) for n,p in options[:3]])


class Review:
    def __init__(self):
        self.pending = None
        self.armed = None
        self.timing = None
        self.phrase = None

    def start(self,words,cues=(),touch=None,practice=False,timing=None):
        # timing = dict(frameAt, restMs) from the live segmenter. Labelled practice examples never carry it,
        # so they cannot contribute to latency statistics.
        self.timing = None if practice else timing
        self.phrase = secrets.token_hex(4)
        self.meaning = None
        self.words = [dict(w) for w in words]
        self.cues = sorted(set(cues).intersection({'NEG','QUESTION','NOD'}))
        self.touch = touch
        self.practice = practice
        return self.refresh()

    def refresh(self):
        self.armed = None
        labels = [w['gloss'] for w in self.words]
        score = min(w['score'] for w in self.words)
        negative = 'NEG' in self.cues or 'NEG' in labels or 'NO' in labels
        sensitive = bool(HIGH.intersection(labels) or negative or self.cues)
        action = decision(labels,score,self.cues)
        # A word picked by the patient is resolved, but its machine score never increases.
        unresolved = [w for w in self.words if not w.get('picked') and
                      (w['score']<.55 or w['gloss']=='UNKNOWN')]
        suggestion = self.touch if 'PAIN' in labels else None
        clarification = meanings(labels,self.cues)
        text = self.meaning or build(labels,self.cues,suggestion)
        reason = ''
        if unresolved:
            action = 'retry'
            reason = 'Choose each uncertain sign or sign again.'
            text = None
        elif clarification and not self.meaning:
            action = 'retry'
            reason = 'Does TWO refer to how many times or how many nights? Choose the intended sentence.'
        elif not text:
            action = 'retry'
            reason = 'The signs or cues are ambiguous. Please sign again or type your message.'
        elif action=='retry' or any(w.get('picked') for w in self.words):
            action = 'confirm'
        # Only two nonclinical greetings are eligible for optional automatic sharing.
        greeting = len(labels)==1 and labels[0] in GREETINGS and not sensitive
        if action=='auto' and not greeting:
            action = 'confirm'
        location = None
        if text and not negative and 'PAIN' in labels:
            location = next((name for name in labels if name in BODY),suggestion)
        self.pending = dict(type='draft',id=secrets.token_hex(8),words=[dict(w) for w in self.words],
                            score=score,high=sensitive,cues=self.cues,action=action,reason=reason,
                            meanings=[] if unresolved else clarification,
                            phrase=self.phrase,timing=self.timing,
                            text=polish(text,score),location=location,practice=self.practice,
                            gestureAllowed=bool(text and greeting and not self.practice))
        return self.pending

    def handle(self,request,now=0):
        draft = self.pending
        if not draft or request.get('id')!=draft['id']:
            return None
        kind = request.get('type')
        if kind=='discard':
            self.pending = self.armed = None
            return dict(type='cleared',id=draft['id'])
        if kind=='clarify':
            index = request.get('option')
            if type(index)!=int or not 0<=index<len(draft['meanings']):
                return None
            self.meaning = draft['meanings'][index]
            return self.refresh()
        if kind=='choose':
            i,j = request.get('word'),request.get('option')
            if type(i)!=int or type(j)!=int or not 0<=i<len(self.words):
                return None
            item = self.words[i]
            if not 0<=j<len(item['options']):
                return None
            self.meaning = None
            item.update(gloss=item['options'][j]['gloss'],picked=True)
            return self.refresh()
        if draft['action']=='retry' or not draft['text']:
            return None
        if kind=='arm' and draft['gestureAllowed']:
            self.armed = now
            return dict(type='armed',id=draft['id'])
        if kind!='confirm':
            return None
        self.pending = self.armed = None
        return dict(type='approved',id=draft['id'],text=draft['text'],
                    location=draft['location'],practice=draft['practice'])

    def gesture(self,cues,now):
        if self.armed is None or not self.pending:
            return None
        if now-self.armed>6000 or 'NEG' in cues:
            self.armed = None
            return dict(type='disarmed',id=self.pending['id'])
        if now-self.armed>=450 and {'NOD','THUMB'}.intersection(cues):
            return self.handle(dict(type='confirm',id=self.pending['id']))
        return None
