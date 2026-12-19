"""Deterministic geometry and fictional messages only."""
import asyncio
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from recognizer.grammar import build
from recognizer.llm_polish import polish
from recognizer.nonmanual import CueDetector
from recognizer.safety import Review,word,decision
from recognizer.practice import sample
from recognizer.server import PACKET,receive

ROOT = Path(__file__).resolve().parents[1]


def pose(dx=0.,dy=0.,raised=False,touch=False,thumb=False):
    row=[1,0,1,1]+[0.0]*249
    def point(i,x,y):
        row[4+i*3:6+i*3]=[x,y]
    for i in range(21):
        point(i,.25,.35)
    point(42,.5,.29)
    point(43,.44,.28)
    point(44,.56,.28)
    point(45,.40,.45)
    point(46,.60,.45)
    point(49,.25,.35)
    point(50,.70,.85)
    point(51,.4,.80)
    point(52,.6,.80)
    for i in (55,60):
        point(i,.50,.19 if raised else .22)
    for i in (64,66,68,70):
        point(i,.45 if i<67 else .55,.25)
    point(71,.50+dx,.29+dy)
    point(72,.5,.38)
    if touch:
        point(8,.50,.702)
    if thumb:
        point(0,.25,.4)
        for i in (8,12,16,20):
            point(i,.25,.37)
            point(i-2,.25,.33)
        point(9,.25,.34)
        for i in (2,3,4):
            point(i,.25,.38-.03*i)
    return row


class TestCues(unittest.TestCase):
    def test_negation_and_nod(self):
        for axis,key in [('dx','NEG'),('dy','NOD')]:
            detector=CueDetector()
            for t,x in enumerate([0,.025,-.025,.025,-.025,0]):
                cue,_=detector.feed(t*130,pose(**{axis:x}))
            self.assertIn(key,cue)
            other='NEG' if key=='NOD' else 'NOD'
            self.assertNotIn(other,cue)
            self.assertFalse(detector.feed(2700,pose())[0])

    def test_no_jitter_or_missing_face(self):
        detector=CueDetector()
        for i in range(32):
            self.assertFalse(detector.feed(i*80,pose(dx=(-1)**i*.001))[0])
        row=pose()
        row[3]=0
        self.assertFalse(detector.feed(2600,row)[0])

    def test_brows(self):
        detector=CueDetector()
        for i in range(31):
            self.assertNotIn('QUESTION',detector.feed(i*100,pose())[0])
        self.assertIsNotNone(detector.baseline)
        for i in range(31,34):
            cues,_=detector.feed(i*100,pose(raised=True))
        self.assertIn('QUESTION',cues)
        self.assertNotIn('QUESTION',detector.feed(3500,pose())[0])

    def test_thumb_and_touch_need_a_hold(self):
        detector=CueDetector()
        self.assertEqual(detector.feed(0,pose(touch=True)),(set(),None))
        self.assertEqual(detector.feed(260,pose(touch=True))[1],'STOMACH')
        for i in range(3,9):
            cues,region=detector.feed(i*100,pose(thumb=True))
        self.assertIn('THUMB',cues)
        self.assertIsNone(region)


class TestLanguage(unittest.TestCase):
    def test_prompts(self):
        prompts=json.loads((ROOT/'data/phrases15.json').read_text(encoding='utf-8-sig'))
        for prompt in prompts:
            cues={'P04':['NEG'],'P07':['QUESTION']}.get(prompt['id'],[])
            sentence=build(prompt['glosses'],cues)
            if prompt['id']=='P11':
                self.assertIsNone(sentence)  # TWO can mean times or nights.
            else:
                self.assertTrue(sentence,prompt)
        self.assertEqual(build(['HEAD','PAIN','TWO','DAY']),'I have had a headache for two days.')
        self.assertEqual(build(['ALLERGY'],['NEG']),'I have no allergies.')
        self.assertEqual(build(['MEDICINE','ALLERGY','NO'],['NEG']),'I have no medicine allergies.')
        self.assertEqual(build(['YOU','MEDICINE','GIVE'],['QUESTION']),'Will you give medicine?')
        self.assertEqual(build(['PAIN'],location='STOMACH'),'I have stomach pain.')

    def test_no_silent_drops(self):
        for tokens,cues,region in [(['HEAD','PAIN'],[],'STOMACH'),(['FEVER'],['QUESTION'],None),
                                  (['MEDICINE','ALLERGY'],['NEG','NOD'],None),
                                  (['FEVER','UNKNOWN'],[],None),(['YES'],['NEG'],None),
                                  (['HEAD','PAIN','DIZZY'],[],None)]:
            self.assertIsNone(build(tokens,cues,region))

    def test_rewrite_guard(self):
        original='I have a headache.'
        for text in ['I have a headache and a fever.','I have no headache.',
                     'I have had a headache for two days.','I need medicine.']:
            self.assertEqual(polish(original,.93,lambda _:text),original)
        self.assertEqual(polish(original,.93,lambda _:'My head hurts.'),'My head hurts.')
        self.assertEqual(polish(original,.62,lambda _:'My head hurts.'),original)
        with patch('recognizer.llm_polish.time.monotonic',side_effect=[10,10.31]):
            self.assertEqual(polish(original,.93,lambda _:'My head hurts.'),original)


class TestSafety(unittest.TestCase):
    def test_boundaries(self):
        for label,expected in [('HELLO',['retry','confirm','confirm','auto']),
                               ('PAIN',['retry','choose','choose','confirm'])]:
            self.assertEqual([decision([label],s) for s in [.549,.55,.799,.8]],expected)
        self.assertEqual(decision(['ALLERGY'],1.,['NEG']),'confirm')
        self.assertEqual(Review().start([word('YES',.99)])['action'],'confirm')

    def test_reject_stale_and_duplicate_confirmations(self):
        r=Review()
        draft=sample(r,'uncertain')
        stale={'id':draft['id'],'type':'confirm'}
        self.assertEqual(draft['score'],.42)
        self.assertIsNone(r.handle(stale))
        self.assertIsNone(r.handle(dict(type='choose',id=draft['id'],word=0,option=-1)))
        corrected=r.handle(dict(type='choose',id=draft['id'],word=0,option=2))
        self.assertEqual(corrected['score'],.42)
        self.assertEqual(corrected['text'],'I have stomach pain.')
        self.assertIsNone(r.handle(stale))
        confirm=dict(type='confirm',id=corrected['id'],text='injected text')
        result=r.handle(confirm)
        self.assertEqual(result['text'],corrected['text'])
        self.assertEqual(result['location'],'STOMACH')
        self.assertIsNone(r.handle(confirm))

    def test_time_needs_explicit_interpretation(self):
        r=Review()
        original=sample(r,'clarify')
        self.assertEqual(original['action'],'retry')
        self.assertIsNone(r.handle(dict(type='confirm',id=original['id'])))
        for option in (0,1):
            d=r.handle(dict(type='clarify',option=option,id=r.pending['id']))
            self.assertEqual(d['text'],original['meanings'][option])
            self.assertIsNone(r.handle(dict(type='confirm',id=original['id'])))
        self.assertEqual(r.handle(dict(type='confirm',id=d['id']))['text'],'I vomited on two nights.')

    def test_gesture_policy(self):
        review=Review()
        d=review.start([word('PAIN',.95)],touch='STOMACH')
        self.assertIsNone(review.handle(dict(id=d['id'],type='arm')))
        self.assertIsNone(review.gesture({'NOD'},800))
        self.assertEqual(review.handle(dict(id=d['id'],type='discard'))['type'],'cleared')
        d=review.start([word('HELLO',.89)])
        self.assertIsNone(review.gesture({'NOD'},1200))
        review.handle(dict(id=d['id'],type='arm'),1500)
        self.assertEqual(review.gesture({'NEG','NOD'},2100)['type'],'disarmed')
        review.handle(dict(id=d['id'],type='arm'),2200)
        self.assertEqual(review.gesture({'THUMB'},2800)['type'],'approved')

    def test_local_socket_negation(self):
        asyncio.run(self._exercise())

    async def _exercise(self):
        from websockets.asyncio.server import serve
        from websockets.asyncio.client import connect

        class Fixture:
            def ranked(self,rows):
                return [('ALLERGY',.76),('FEVER',.14),('COUGH',.10)]
        async def handler(ws):
            await receive(ws,Fixture())
        async with serve(handler,'127.0.0.1',0) as server:
            port=server.sockets[0].getsockname()[1]
            async with connect(f'ws://127.0.0.1:{port}/ws') as socket:
                for i in range(34):
                    row=pose(dx=[0,.025,0,-.025][i%4] if i<17 else 0)
                    if i<17:
                        for index in (0,4,8,12,16,20):
                            row[4+index*3]+=.025*(i%2)
                    else:
                        row[5]=.89
                    await socket.send(PACKET.pack(1,i*60,1.,*row))
                while True:
                    packet=await asyncio.wait_for(socket.recv(),timeout=4)
                    if packet=='recognizing':
                        continue
                    draft=json.loads(packet)
                    if draft['type']=='draft':
                        break
                self.assertEqual(draft['text'],'I have no allergies.')
                self.assertEqual(draft['action'],'choose')
                self.assertEqual(len(draft['words'][0]['options']),3)
                await socket.send(json.dumps(dict(type='confirm',id=draft['id'])))
                while True:
                    message=json.loads(await asyncio.wait_for(socket.recv(),timeout=3))
                    if message['type']=='approved':
                        break
                self.assertEqual(message['text'],draft['text'])


class TestDraftTiming(unittest.TestCase):
    """Step 10: live drafts carry when the hands dropped. Practice drafts never do."""

    def test_live_draft_carries_timing_and_a_phrase_id(self):
        timing = dict(frameAt=12345.5,restMs=612.0)
        draft = Review().start([word('HEAD',.95),word('PAIN',.95)],timing=timing)
        self.assertEqual(draft['timing'],timing)
        self.assertEqual(len(draft['phrase']),8)
        json.dumps(draft,allow_nan=False)

    def test_corrections_keep_the_original_phrase_timing(self):
        review = Review()
        first = review.start([word('UNKNOWN',.42,[('HEAD',.42),('CHEST',.33)]),word('PAIN',.95)],
                             timing=dict(frameAt=1000.0,restMs=600.0))
        again = review.handle(dict(type='choose',id=first['id'],word=0,option=1))
        self.assertNotEqual(again['id'],first['id'])
        self.assertEqual((again['phrase'],again['timing']),(first['phrase'],first['timing']))
        later = review.start([word('HELLO',.95)],timing=dict(frameAt=9000.0,restMs=601.0))
        self.assertNotEqual(later['phrase'],first['phrase'])

    def test_practice_examples_cannot_feed_latency_statistics(self):
        draft = Review().start([word('HEAD',.9),word('PAIN',.9)],practice=True,
                               timing=dict(frameAt=1.0,restMs=600.0))
        self.assertIsNone(draft['timing'])
        self.assertIsNone(sample(Review(),'headache')['timing'])

    def test_segmenter_reports_how_long_the_hands_were_down(self):
        from recognizer.segmenter import REST_MS,Segmenter
        segmenter = Segmenter(lambda rows:('X',1.))
        self.assertEqual(segmenter.rest_ms,REST_MS)
        self.assertEqual(REST_MS,600)

