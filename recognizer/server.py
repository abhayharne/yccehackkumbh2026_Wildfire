"""Local landmark input and optional patient-only sign candidates."""
import asyncio
import json
import math
from pathlib import Path
import struct

from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

from .nonmanual import CueDetector
from .safety import Review,word
from .practice import sample

PACKET = struct.Struct('<256f')


def decode(packet):
    if not isinstance(packet, bytes) or len(packet) != PACKET.size:
        raise ValueError('Wrong frame size')
    version, timestamp, aspect, *features = PACKET.unpack(packet)
    if (version != 1 or not math.isfinite(timestamp) or timestamp < 0 or not 0.1 <= aspect <= 10
            or not all(map(math.isfinite, features)) or any(v not in (0,1) for v in features[:4])):
        raise ValueError('Invalid frame')
    return timestamp, features


MODEL = Path(__file__).resolve().parents[1]/'models/signs.onnx'


# Only explicitly supported INCLUDE labels are translated into review glosses.
# Keep the classifier's original labels intact for dataset evaluation.
def review_gloss(label):
    return {'INCLUDE/HELLO': 'HELLO', 'INCLUDE/THANK YOU': 'THANK-YOU'}.get(label, label)


async def receive(ws, classifier=None, practice=False):
    demo = practice and ws.request.path=='/practice'
    if not demo and ws.request.path!='/ws':
        return await ws.close(1008, 'Unknown path')
    segmenter = None
    if classifier is not None and not demo:
        from .segmenter import Segmenter
        segmenter = Segmenter(classifier)
    detector = CueDetector()
    review = Review()
    signals, locations = set(),set()
    count, last, telemetry = 0, -1, -1000

    async def send(payload):
        if payload:
            await ws.send(json.dumps(payload,allow_nan=False))

    try:
        async for packet in ws:
            if isinstance(packet,str):
                request = json.loads(packet)
                if not isinstance(request,dict):
                    raise ValueError('Invalid review command')
                if demo and request.get('type')=='sample':
                    if not review.pending and isinstance(request.get('key'),str):
                        await send(sample(review,request['key']))
                    continue
                result = review.handle(request,last)
                if result:
                    detector.reset_motion()
                    if segmenter:
                        segmenter.reset()
                    signals.clear()
                    locations.clear()
                    await send(result)
                continue
            if demo:
                raise ValueError('Practice accepts sample IDs only')
            timestamp, features = decode(packet)
            if timestamp<=last:
                continue
            if last>=0 and timestamp-last>750:
                signals.clear()
                locations.clear()
                review.armed = None
            last = timestamp
            count += 1
            if count==1 or count%60==0:
                await ws.send('received' if segmenter is None else 'recognizing')
            cues,region = detector.feed(timestamp,features,PACKET.unpack(packet)[2])
            if timestamp-telemetry>=250:
                telemetry = timestamp
                await send(dict(type='cues',active=sorted(cues),calibrated=detector.baseline is not None))
            if review.pending:
                await send(review.gesture(cues,timestamp))
                continue
            if segmenter is None:
                continue
            phrase = await asyncio.to_thread(segmenter.feed,timestamp,features)
            if segmenter.clip or segmenter.words or phrase:
                signals.update(cues)
                if region:
                    locations.add(region)
            else:
                signals.clear()
                locations.clear()
            if phrase:
                words = [word(review_gloss(label),score,
                              [(review_gloss(name),value) for name,value in options])
                         for label,score,options in phrase]
                # Competing locations require clarification. Do not select the nearest by accident.
                touch = next(iter(locations)) if len(locations)==1 else 'AMBIGUOUS' if locations else None
                draft = review.start(words,signals,touch)
                print('Local review:',len(words),'signs,',draft['action'],flush=True)
                await send(draft)
                signals.clear()
                locations.clear()
                detector.reset_motion()
    except ValueError:
        await ws.close(1007, 'Invalid local packet')
    except ConnectionClosed:
        pass


def listener(port=5173, model_path=MODEL, practice=False, phrases=False):
    classifier = None
    if phrases:
        from .phrases import PhraseModel, receive_phrases
        classifier = PhraseModel()
        print('Clinical phrase capture loaded',len(classifier.labels),'signs',flush=True)
    elif model_path and Path(model_path).is_file():
        from .segmenter import Classifier
        classifier = Classifier(model_path)
        print('Loaded sign classifier with',len(classifier.labels),'classes',flush=True)
    else:
        print('No trained sign model. Landmark transport only.',flush=True)

    async def handle(ws):
        if phrases and ws.request.path=='/ws':
            return await receive_phrases(ws,classifier)
        await receive(ws,classifier,practice)

    return serve(handle,'127.0.0.1',8000,compression=None,max_size=PACKET.size,
                 origins=[f'http://{host}:{port}' for host in ('localhost','127.0.0.1')])


async def main():
    async with listener():
        await asyncio.Future()


if __name__ == '__main__':
    asyncio.run(main())
