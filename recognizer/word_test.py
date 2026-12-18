"""Local single-sign test. Never interpret a word as a clinical sentence."""
import asyncio
import json
import secrets

import numpy as np
from websockets.exceptions import ConnectionClosed

from training.local_hands import OUT, embed, scores
from .server import decode


class HandModel:
    def __init__(self, path=OUT/'kernel.npz'):
        with np.load(path, allow_pickle=False) as data:
            self.model = {k:data[k] for k in ('labels', 'x', 'width', 'weights')}
        self.labels = self.model['labels']

    def rank(self, clip):
        x = embed(np.asarray(clip, dtype=np.float32))
        values = scores(self.model, x[None])[0]
        if not np.isfinite(values).all():
            raise ValueError('Invalid hand scores')
        # Kernel regression produces rankings, not calibrated probabilities.
        return [str(self.labels[i]) for i in np.argsort(-values)[:3]]


class Capture:
    """Bound one clip by hand entry and exit. Ignore short detection gaps."""
    def __init__(self):
        self.rows = []
        self.last = self.seen = self.start = None

    def feed(self, t, row):
        if self.last is not None and t <= self.last:
            return
        if self.last is not None and t - self.last > 1200:
            self.rows.clear()
        self.last = t
        hands = np.asarray(row[4:130], dtype=np.float32).reshape(2,21,3)
        hands *= np.asarray(row[:2], dtype=np.float32)[:,None,None]
        visible = any(row[i] and hands[i,0,1] < .96 for i in range(2))
        if visible:
            if not self.rows:
                self.start = t
            self.seen = t
            self.rows.append(hands)
            if len(self.rows) == 1:
                return 'signing'
            if t-self.start < 4000 and len(self.rows)<150:
                return
        elif not self.rows or t-self.seen < 450:
            return
        clip, self.rows = self.rows, []
        if len(clip)<5 or self.seen-self.start<220:
            return 'short'
        return clip


class WordReview:
    def __init__(self):
        self.pending = None

    def draft(self, options, index=None):
        self.options = options
        self.pending = dict(type='draft', id=secrets.token_hex(10), wordTest=True,
            practice=False, location=None, words=[dict(gloss=options[0],
                options=[dict(gloss=o) for o in options])],
            text=None if index is None else options[index],
            action='retry' if index is None else 'confirm',
            reason='Select the intended word or discard and sign again.' if index is None
            else 'Check the selected word before sending it to the doctor.')
        return self.pending

    def handle(self, packet):
        pending = self.pending
        if not pending or packet.get('id')!=pending['id']:
            return
        kind = packet.get('type')
        if kind=='choose':
            index = packet.get('option')
            if packet.get('word')==0 and type(index) is int and 0<=index<len(self.options):
                return self.draft(self.options, index)
        elif kind=='discard':
            self.pending = None
            return dict(type='cleared', id=pending['id'])
        elif kind=='confirm' and pending['text']:
            self.pending = None
            return dict(type='approved', id=pending['id'], text=pending['text'],
                        wordTest=True, location=None, practice=False)


async def receive_words(ws, model):
    capture, review = Capture(), WordReview()
    async def send(payload):
        await ws.send(json.dumps(payload, allow_nan=False))
    def status(message):
        return dict(type='wordStatus', message=message)
    ready = status(f'{len(model.labels)} signs loaded. Raise your hands and sign one word.')
    try:
        await send(ready)
        async for packet in ws:
            if isinstance(packet, str):
                request = json.loads(packet)
                if not isinstance(request, dict):
                    raise ValueError('Invalid request')
                result = review.handle(request)
                if result:
                    await send(result)
                    if not review.pending:
                        capture = Capture()
                        await send(ready)
                continue
            if review.pending:
                continue
            result = capture.feed(*decode(packet))
            if isinstance(result, list):
                options = await asyncio.to_thread(model.rank, result)
                await send(status('Review your word below.'))
                await send(review.draft(options))
            elif result == 'signing':
                await send(status('Reading your sign. Lower both hands out of view to finish.'))
            elif result == 'short':
                await send(status('Too few frames. Try signing more slowly for 1–2 seconds.'))
    except (ValueError, TypeError):
        await ws.close(1007, 'Invalid word test input')
    except ConnectionClosed:
        pass
