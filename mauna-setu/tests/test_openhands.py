import unittest
import importlib.util

import numpy as np

from recognizer.openhands import MODEL, OpenHands, SingleSign, preprocess


class TestOpenHands(unittest.TestCase):
    def test_normalization(self):
        frames=np.ones((20,27,2),dtype=np.float32)*.5
        frames[:,3,0]=.25
        frames[:,4,0]=.75
        result=preprocess(frames)
        self.assertEqual(result.shape,(1,2,20,27))
        np.testing.assert_allclose(result[0,0,0,3:5],[-.5,.5])
        for bad in (frames[:2],np.zeros_like(frames),frames*np.nan):
            with self.assertRaises(ValueError):
                preprocess(bad)

    def test_requires_explicit_choice(self):
        review=SingleSign()
        first=review.start([('HELLO',.999),('DOCTOR',.0009),('MEDICINE',.0001)])
        self.assertIsNone(review.handle(dict(type='confirm',id=first['id'])))
        picked=review.handle(dict(type='choose',id=first['id'],word=0,option=1))
        self.assertIsNone(review.handle(dict(type='confirm',id=first['id'])))
        self.assertEqual(picked['words'][0]['score'],.0009)
        cmd=dict(type='confirm',id=picked['id'])
        self.assertEqual(review.handle(cmd)['text'],'Selected sign: DOCTOR')
        self.assertIsNone(review.handle(cmd))
        other=review.start([('HELLO',1)])
        review.handle(dict(type='discard',id=other['id']))
        self.assertIsNone(review.pending)

    @unittest.skipUnless(MODEL.is_file() and importlib.util.find_spec('paddle')
                         and importlib.util.find_spec('setuptools'),'Needs the checkpoint and Paddle environment')
    def test_converted_graph(self):
        import paddle as pd
        import paddle.nn.functional as F
        import setup_openhands
        model=OpenHands()
        self.assertEqual(model.labels,setup_openhands.vocabulary())
        self.assertIn('DOCTOR',model.labels)
        self.assertNotIn('PAIN',model.labels)
        w={k:pd.to_tensor(v.copy()) for k,v in setup_openhands.weights().items()}

        def bn(x,path):
            return F.batch_norm(x,w[path+'.running_mean'],w[path+'.running_var'],
                                w[path+'.weight'],w[path+'.bias'],training=False)

        def conv(x,path,stride=1,pad=0):
            return F.conv2d(x,w[path+'.weight'],w[path+'.bias'],stride=[stride,1],padding=[pad,0])

        for length in [15,32,57]:
            frames=np.random.default_rng(length).uniform(.2,.8,(length,27,2)).astype('float32')
            sample=preprocess(frames)
            x=pd.to_tensor(sample).transpose([0,3,1,2]).reshape([1,54,length])
            x=bn(x,'encoder.data_bn').reshape([1,27,2,length]).transpose([0,2,3,1])
            for i in range(10):
                key='encoder.st_gcn_networks.'+str(i)+'.'
                stride=2 if i in (4,7) else 1
                residual=x if i else 0
                if stride==2:
                    residual=bn(conv(x,key+'residual.0',2),key+'residual.1')
                y=conv(x,key+'gcn.conv')
                adj=w['encoder.A']*w['encoder.edge_importance.'+str(i)]
                a,b=pd.split(y,2,axis=1)
                y=pd.matmul(a,adj[0])+pd.matmul(b,adj[1])
                y=F.relu(bn(y,key+'tcn.0'))
                x=F.relu(bn(conv(y,key+'tcn.2',stride,4),key+'tcn.3')+residual)
            logits=x.mean(axis=[2,3])@w['decoder.classifier.weight'].T+w['decoder.classifier.bias']
            expected=F.softmax(logits,axis=1).numpy()
            actual=model.engine.run(None,{'pose':sample})[0]
            np.testing.assert_allclose(actual,expected,rtol=1e-3,atol=1e-5)
            self.assertEqual(model.ranked(frames)[0][0],model.labels[expected.argmax()])
