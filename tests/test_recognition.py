"""Artificial geometry, not ISL examples. No files are saved under data/ or models/."""
import asyncio
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
from websockets.asyncio.client import connect

from recognizer.normalize import normalize, mirror, augment, canonical, FEATURES
from recognizer.segmenter import Segmenter, Classifier
from recognizer.server import PACKET,receive
from training.train import load, train


def motion(kind=0, frames=32, scale=.21, center=(.5,.44), phase=0.):
    # Four artificial horizontal waves performed at different heights.
    a = np.zeros((frames,253),np.float32)
    a[:,:4] = 1
    p = a[:,4:].reshape(frames,83,3)
    p[:,45,0],p[:,46,0] = -.5,.5
    p[:,51:53,1] = 1.6
    t = np.linspace(0,2*np.pi,frames)+phase
    p[:,:42,1] = -1.1+.5*kind
    for i in (0,1):
        p[:,i*21:(i+1)*21,0] = (i-.5)+.28*np.sin(t[:,None])
        p[:,i*21:(i+1)*21,1] -= np.arange(21)[None,:]*.006
        p[:,49+i] = p[:,i*21]
    p *= scale
    p[:,:,:2] += center
    return a


def rest(n):
    a = motion(frames=n)
    p = a[:,4:].reshape(n,83,3)
    p[:,:42,1] = .72
    p[:,49:51,1] = .72
    return a


def sequence():
    return np.concatenate([np.concatenate([motion(i),rest(5)]) for i in range(4)]+[rest(13)])


class TestFeatures(unittest.TestCase):
    def test_translation_and_scale(self):
        original = normalize(motion())
        shifted = normalize(motion(scale=.13,center=(.31,.34)))
        self.assertEqual(original.shape,(32,754))
        np.testing.assert_allclose(original,shifted,atol=2e-6)
        a = motion()
        a[:,4:4+63:3] += .02
        moved = normalize(a)
        self.assertFalse(np.allclose(original[:,4:67],moved[:,4:67]))
        np.testing.assert_allclose(original[:,253:379],moved[:,253:379],atol=2e-6)

    def test_mask_and_velocity(self):
        a = motion()
        a[9:12,0] = 0
        a[9:12,4:67] = 0
        x = normalize(a)
        self.assertFalse(x[9:12,4:67].any())
        self.assertFalse(x[9:12,253:316].any())
        self.assertFalse(x[9:13,379:442].any())
        self.assertTrue(x[5,379:442].any())
        a[:,2] = 0
        with self.assertRaises(ValueError):
            normalize(a)

    def test_mirroring_and_resampling(self):
        a = motion(frames=19)
        a[:,0],a[:,4:67] = 0,0
        flipped = mirror(a)
        self.assertTrue((flipped[:,1]==0).all())
        np.testing.assert_allclose(mirror(flipped),a,atol=1e-6)
        x = normalize(augment(a,np.random.default_rng(8)))
        self.assertEqual(x.shape,(32,FEATURES))
        self.assertTrue(np.isfinite(x).all())

    def test_segment_boundaries(self):
        def identify(rows):
            _,p = canonical(rows)
            return str(round((float(p[:,0,1].mean())+1.1)/.5)),.9
        s = Segmenter(identify)
        answers = [(i,r) for i,row in enumerate(sequence()) if (r:=s.feed(i*50,row))]
        self.assertEqual(len(answers),1)
        self.assertEqual([item[0] for item in answers[0][1]],list('0123'))
        self.assertEqual(answers[0][0]-(3*37+32),12)
        s = Segmenter(lambda rows:('unsafe',.2))
        replies = [r for i,row in enumerate(np.vstack([motion(),rest(15)])) if (r:=s.feed(50*i,row))]
        self.assertEqual(replies[0][0][0],'UNKNOWN')

    def test_continuous_windows_and_timeout(self):
        def dominant(rows):
            _,points=canonical(rows)
            return ('A' if points[:,0,1].mean()<-.35 else 'B'),.84
        s = Segmenter(dominant)
        stream=np.vstack([motion(0,48),motion(3,48),rest(15)])
        phrases = [r for i,row in enumerate(stream) if (r:=s.feed(i*50,row))]
        self.assertEqual([[w[0] for w in phrase] for phrase in phrases],[['A','B']])
        s = Segmenter(dominant)
        for i,row in enumerate(motion()):
            s.feed(i*50,row)
        self.assertIsNone(s.feed(1200,rest(1)[0]))
        self.assertFalse(any(s.feed(4000+i*50,row) for i,row in enumerate(rest(14))))

    def test_holdout_and_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for i in range(1,6):
                d=root/f'clinical/S0{i}/HEAD'
                d.mkdir(parents=True)
                np.save(d/'001.npy',motion(phase=i*.1))
            sets=load(root)
            self.assertEqual([len(sets[k]) for k in ('train','val')],[3,1])
            self.assertNotIn('test',sets)
            np.save(root/'clinical/S04/HEAD/001.npy',motion(phase=.1))
            with self.assertRaisesRegex(ValueError,'crosses'):
                load(root)


@unittest.skipUnless(importlib.util.find_spec('paddle') and importlib.util.find_spec('onnxruntime')
                     and importlib.util.find_spec('setuptools'),'Training environment required')
class TestRoundTrip(unittest.TestCase):
    def test_train_export_stream(self):
        with tempfile.TemporaryDirectory() as temp:
            model = Path(temp)/'fixture.onnx'
            dataset = [(motion(i,frames=28+j,phase=j/10),f'PATTERN_{i}') for i in range(4) for j in range(6)]
            val = [(motion(i,frames=35,scale=.17,center=(.4,.42)),f'PATTERN_{i}') for i in range(4)]
            losses = train(dataset,val,model,epochs=10,batch_size=8,synthetic=True)
            self.assertLess(losses[-1],losses[0])
            with self.assertRaisesRegex(ValueError,'Synthetic'):
                Classifier(model)
            engine = Classifier(model,allow_synthetic=True)
            predictions = [engine(a) for a,_ in val]
            print('Synthetic patterns only:',predictions)
            self.assertEqual([x[0] for x in predictions],[label for _,label in val])
            asyncio.run(self.stream(engine))

    async def stream(self,engine):
        from websockets.asyncio.server import serve
        async def handler(ws):
            await receive(ws,engine)
        async with serve(handler,'127.0.0.1',0) as server:
            port = server.sockets[0].getsockname()[1]
            async with connect(f'ws://127.0.0.1:{port}/ws') as socket:
                for i,row in enumerate(sequence()):
                    await socket.send(PACKET.pack(1,i*50,16/9,*row))
                while True:
                    item=await asyncio.wait_for(socket.recv(),timeout=10)
                    if item!='recognizing' and json.loads(item)['type']=='draft':
                        break
                packet=json.loads(item)
                self.assertEqual(packet['type'],'draft')
                self.assertEqual([w['gloss'] for w in packet['words']],[f'PATTERN_{i}' for i in range(4)])
