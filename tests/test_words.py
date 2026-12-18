"""Local word mode tests. The saved clip is only used here, never by the call."""
import asyncio
import json
import socket
from unittest.mock import patch
from run import bind_word_port
from signaling.server import main as serve_call
from types import SimpleNamespace
import unittest
import numpy as np

from recognizer.word_test import HandModel, Capture, WordReview, receive_words, OUT
from recognizer.server import PACKET
from signaling.server import page
from training.train_isl500 import CACHE, read


class WordTests(unittest.IsolatedAsyncioTestCase):
    async def test_busy_port(self):
        with socket.socket() as busy, socket.socket() as selected:
            busy.bind(('127.0.0.1',0))
            busy.listen()
            port = busy.getsockname()[1]
            bind_word_port(selected, port)
            replacement = selected.getsockname()[1]
            self.assertNotEqual(port,replacement)
            urls = []
            ready = asyncio.Event()
            def capture(url):
                urls.append(url)
                if len(urls)==2:
                    ready.set()
            args = SimpleNamespace(lan=False, connect=None, port=port, open_tabs=True)
            with patch('webbrowser.open_new_tab',side_effect=capture):
                task = asyncio.create_task(serve_call(args, word_handler=object(),bound_socket=selected))
                try:
                    await asyncio.wait_for(ready.wait(),3)
                    self.assertEqual(urls,[f'http://127.0.0.1:{replacement}/{role}?room=demo'
                                           for role in ('patient','doctor')])
                finally:
                    task.cancel()
                    with self.assertRaises(asyncio.CancelledError):
                        await task

    def test_private(self):
        review = WordReview()
        draft = review.draft(['HEAD','HELP','HELLO'])
        def act(kind, **fields):
            return review.handle(dict(type=kind,id=draft['id'],**fields))
        self.assertIsNone(act('confirm'))
        self.assertIsNone(act('choose',word=0,option=3))
        chosen = act('choose',word=0,option=1)
        self.assertIsNone(act('confirm'))
        self.assertEqual(review.handle(dict(type='discard',id=chosen['id']))['type'],'cleared')
        self.assertFalse(review.pending)

    def test_routes(self):
        for role in ('doctor','patient'):
            req = SimpleNamespace(path='/'+role+'?room=demo')
            self.assertIn(b'data-words="true"', page(None,req,True).body)
            self.assertNotIn(b'data-words', page(None,req).body)

    def test_missing_hand(self):
        c = Capture()
        for t in range(0,5000,100):
            self.assertIsNone(c.feed(t,[0.]*253))

    @unittest.skipUnless((OUT/'kernel-files.json').exists(),'ISL500 files required')
    async def test_clip(self):
        paths = json.loads((OUT/'kernel-files.json').read_text())
        sample = next((CACHE/s for s in paths if 'hello__' in s.lower() and (CACHE/s).exists()),None)
        if not sample:
            self.skipTest('No local HELLO sample')
        raw = read(sample)
        packets = []
        for i,frame in enumerate(np.concatenate([raw,np.zeros((22,2,21,3))])):
            valid = np.abs(frame).sum((1,2))>0
            packets.append(PACKET.pack(1,i*33.,1.6,*map(float,valid),0,0,*frame.ravel(),*([0.]*123)))
        events = []
        class Socket:
            async def send(self, msg):
                events.append(json.loads(msg))

            async def __aiter__(self):
                for packet in packets:
                    yield packet
                draft = events[-1]
                if draft['type']!='draft':
                    raise AssertionError(events)
                choices = [o['gloss'] for o in draft['words'][0]['options']]
                print('HELLO fixture ranked:', choices)
                yield json.dumps(dict(type='choose',id=draft['id'],word=0,option=choices.index('HELLO')))
                assert not any(e['type']=='approved' for e in events)
                yield json.dumps(dict(type='confirm',id=events[-1]['id']))

        await receive_words(Socket(),HandModel())
        self.assertEqual([e['text'] for e in events if e['type']=='approved'],['HELLO'])
