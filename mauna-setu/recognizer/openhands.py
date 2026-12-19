"""Patient-local OpenHands isolated-sign recognition with explicit review."""
import asyncio
import json
import secrets
from pathlib import Path

import numpy as np
from websockets.exceptions import ConnectionClosed

MODEL = Path(__file__).resolve().parents[1]/'models/openhands/include_stgcn.onnx'
MAX_FRAMES = 180


def preprocess(frames):
    # OpenHands PoseSelect minimal_27, then clip-level CenterAndScaleNormalize.
    x=np.asarray(frames,dtype=np.float32)
    if x.ndim!=3 or x.shape[1:]!=(27,2) or not 8<=len(x)<=MAX_FRAMES:
        raise ValueError('Sign for at least eight tracked frames. Try again.')
    if not np.isfinite(x).all() or np.max(np.abs(x))>5:
        raise ValueError('Invalid landmarks. Please try again.')
    left,right=x[:,3],x[:,4]
    width=np.linalg.norm(left-right,axis=1)
    if np.mean(width>.03)<.75 or np.mean(np.any(x[:,7:]!=0,axis=(1,2)))<.35:
        raise ValueError('Keep both shoulders and the signing hand in the frame.')
    center=((left+right)/2).mean(axis=0)
    normalized=(x-center)/width.mean()
    return np.ascontiguousarray(normalized.transpose(2,0,1)[None])


class OpenHands:
    def __init__(self,path=MODEL):
        import onnxruntime as ort
        if not path.is_file():
            raise ValueError('OpenHands weights missing. Run python setup_openhands.py')
        options=ort.SessionOptions()
        options.intra_op_num_threads=2
        self.engine=ort.InferenceSession(str(path),options,providers=['CPUExecutionProvider'])
        meta=json.loads(self.engine.get_modelmeta().custom_metadata_map['openhands'])
        self.labels=meta['labels']
        if (len(set(self.labels))!=263 or len(self.labels)!=263 or meta['layout']!='minimal_27'
                or self.engine.get_outputs()[0].shape!=[1,263]):
            raise ValueError('Unexpected OpenHands vocabulary or layout. Rerun setup_openhands.py.')

    def ranked(self,frames):
        scores=self.engine.run(['probabilities'],{'pose':preprocess(frames)})[0][0]
        if not np.isfinite(scores).all():
            raise ValueError('Prediction failed. Try again.')
        return [(self.labels[i],float(scores[i])) for i in np.argsort(-scores)[:3]]


class SingleSign:
    """A model score alone can never cause a message to be sent."""
    def __init__(self):
        self.pending=None

    def start(self,options):
        self.pending=dict(type='draft',mode='openhands',practice=False,phrase=secrets.token_hex(6),
                          id=secrets.token_hex(8),text=None,action='retry',location=None,
                          reason='Choose the correct sign or discard. Scores are model estimates.',
                          words=[dict(gloss='UNKNOWN',score=options[0][1],
                                      options=[dict(gloss=k,score=v) for k,v in options])])
        return self.pending

    def handle(self,msg):
        current=self.pending
        if not current or current['id']!=msg.get('id'):
            return
        kind=msg.get('type')
        if kind=='choose' and msg.get('word')==0:
            index=msg.get('option')
            choices=current['words'][0]['options']
            if type(index)!=int or not 0<=index<len(choices):
                return
            item=choices[index]
            self.pending=dict(current,id=secrets.token_hex(8),text='Selected sign: '+item['gloss'],
                              action='confirm',reason='Check this single word before sending.',
                              words=[dict(item,picked=True,options=choices)])
            return self.pending
        if kind=='discard':
            self.pending=None
            return dict(type='cleared',id=current['id'])
        if kind=='confirm' and current['action']=='confirm':
            self.pending=None
            return dict(type='approved',text=current['text'],id=current['id'],practice=False,location=None)


async def receive_sign(ws,model):
    if ws.request.path!='/ws':
        return await ws.close(1008,'Unknown path')
    review=SingleSign()
    frames=None

    async def send(record):
        await ws.send(json.dumps(record,allow_nan=False))

    try:
        await send(dict(type='openhands',state='ready',labels=sorted(model.labels)))
        async for packet in ws:
            if isinstance(packet,bytes):
                if frames is None:
                    continue
                if len(packet)!=27*2*4:
                    return await ws.close(1007,'Wrong OpenHands packet')
                frames.append(np.frombuffer(packet,dtype='<f4').reshape(27,2))
                if len(frames)<MAX_FRAMES:
                    continue
                msg={'type':'finish'}
            else:
                msg=json.loads(packet)
                if not isinstance(msg,dict):
                    return await ws.close(1007,'Invalid command')
            kind=msg.get('type')
            if kind=='begin' and frames is None and not review.pending:
                frames=[]
                await send(dict(type='openhands',state='capturing'))
            elif kind=='finish' and frames is not None:
                clip,frames=frames,None
                try:
                    options=await asyncio.to_thread(model.ranked,clip)
                except ValueError as error:
                    await send(dict(type='openhands',state='ready',error=str(error)))
                    continue
                await send(review.start(options))
            else:
                result=review.handle(msg)
                if result:
                    await send(result)
                    if not review.pending:
                        await send(dict(type='openhands',state='ready'))
    except ConnectionClosed:
        pass
    except ValueError:
        await ws.close(1007,'Invalid command')
