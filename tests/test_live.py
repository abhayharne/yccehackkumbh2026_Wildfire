"""Live signing: no confirmation step, signs end when the hands rest, and the doctor gets them quickly."""
import json
import unittest

import numpy as np

from recognizer.phrases import PhraseCapture, receive_phrases, sentence
from recognizer.safety import word
from recognizer.server import PACKET


class Model:
    """Stands in for the trained ranker. Every segment of signing reads as one fixed sign."""
    labels = ['HELLO']

    def __init__(self, gloss='HELLO'):
        self.gloss = gloss
        self.segments = []

    def read(self, frames):
        self.segments.append(frames[-1][0]-frames[0][0])
        item = word(self.gloss,.85,[(self.gloss,.9)])
        item.update(top=.9,ms=float(self.segments[-1]))
        return [item]


def packet(t, x=None, y=None):
    """One right hand with its wrist at (x, y), or no hands."""
    hand = np.zeros((2,21,3),np.float32)
    if x is not None:
        hand[0,:,0] = x+np.linspace(0,.05,21)
        hand[0,:,1] = y-np.linspace(0,.08,21)
    return PACKET.pack(1,float(t),1.6,float(x is not None),0,0,0,*hand.ravel(),*([0.]*123))


def wave(start, y=.4, ms=900):
    """A sign: the hand rises from the lap, waves and stays up."""
    frames = [(start+i*33, .5, .9-(.9-y)*i/6) for i in range(6)]
    t = frames[-1][0]
    return frames+[(t+i*33, .5+.08*np.sin(i/2), y) for i in range(1,ms//33)]


def play(capture, frames):
    events = []
    for t,x,y in frames:
        event = capture.feed(packet(t,x,y))
        if event:
            events.append((t,event))
    return events


class LiveTests(unittest.IsolatedAsyncioTestCase):
    def test_hands_rest_in_view(self):
        """Lowering the hands without leaving the frame ends the sign and sends it."""
        capture = PhraseCapture(Model(),live=True)
        frames = wave(1000)
        stop = frames[-1][0]
        frames += [(stop+i*33, .5, .88) for i in range(1,80)]       # Hands rest in the lap, in view
        events = [(t,e) for t,e in play(capture,frames) if e['type']=='live']
        self.assertEqual([e['final'] for _,e in events],[False,True])
        self.assertEqual(events[0][1]['text'],'Hello…')
        self.assertEqual(events[1][1]['text'],'Hello.')
        self.assertLess(events[0][0]-stop,600)
        self.assertLess(events[1][0]-stop,1500)

    def test_hands_held_up(self):
        """Stopping with the hands still raised also ends the sign within the latency budget."""
        capture = PhraseCapture(Model(),live=True)
        frames = wave(1000)
        stop = frames[-1][0]
        frames += [(stop+i*33, frames[-1][1], .4) for i in range(1,80)]
        final = [(t,e) for t,e in play(capture,frames) if e['type']=='live' and e['final']]
        self.assertEqual([e['text'] for _,e in final],['Hello.'])
        self.assertLess(final[0][0]-stop,1500)
        # Lowering the hands afterwards is not another sign.
        t = frames[-1][0]
        after = play(capture,[(t+i*33, .5, min(.9,.4+i*.05)) for i in range(1,12)]+
                             [(t+400+i*33, None, None) for i in range(40)])
        self.assertFalse([e for _,e in after if e['type']=='live'])

    def test_hands_leave(self):
        capture = PhraseCapture(Model(),live=True)
        frames = wave(1000)
        stop = frames[-1][0]
        frames += [(stop+i*33, None, None) for i in range(1,40)]
        events = [(t,e) for t,e in play(capture,frames) if e['type']=='live']
        self.assertEqual([e['text'] for _,e in events],['Hello…','Hello.'])
        self.assertLess(events[0][0]-stop,400)
        self.assertLess(events[1][0]-stop,1000)

    def test_two_signs_one_sentence(self):
        model = Model()
        capture = PhraseCapture(model,live=True)
        first = wave(1000)
        t = first[-1][0]
        gap = [(t+i*33, None, None) for i in range(1,12)]            # A short break between signs
        model.gloss = 'HELLO'
        events = play(capture,first+gap)
        model.gloss = 'DOCTOR'
        second = wave(gap[-1][0]+33)
        t = second[-1][0]
        events += play(capture,second+[(t+i*33, None, None) for i in range(1,40)])
        live = [e for _,e in events if e['type']=='live']
        self.assertEqual([e['text'] for e in live],['Hello…','Hello doctor…','Hello, doctor.'])
        self.assertEqual(len({e['id'] for e in live}),1)

    def test_idle_hands_send_nothing(self):
        capture = PhraseCapture(Model(),live=True)
        rng = np.random.default_rng(0)
        frames = [(1000+i*33, .5+rng.normal(0,.002), .88+rng.normal(0,.002)) for i in range(300)]
        self.assertFalse([e for _,e in play(capture,frames) if e['type']=='live'])

    def test_unmatched_signs_still_reach_the_doctor(self):
        text,location = sentence([word('DAY',.85),word('UNKNOWN',0.),word('GIVE',.85)])
        self.assertEqual(text,'Day give.')
        self.assertEqual(sentence([word('HEAD',.85),word('PAIN',.85)]),('I have a headache.','HEAD'))
        self.assertEqual(sentence([word('UNKNOWN',0.)]),(None,None))

    async def test_socket_sends_without_confirmation(self):
        frames = wave(1000)
        stop = frames[-1][0]
        frames += [(stop+i*33, None, None) for i in range(1,40)]
        sent = []

        class Socket:
            async def send(self, message):
                sent.append(json.loads(message))

            async def __aiter__(self):
                for t,x,y in frames:
                    yield packet(t,x,y)

        await receive_phrases(Socket(),Model(),live=True)
        self.assertNotIn('draft',[e['type'] for e in sent])
        self.assertEqual([e['text'] for e in sent if e['type']=='live' and e['final']],['Hello.'])


if __name__ == '__main__':
    unittest.main()
