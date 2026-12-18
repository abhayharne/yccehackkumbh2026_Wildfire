"""Local landmark input and optional patient-only sign candidates."""
import asyncio
import json
import math
from pathlib import Path
import struct

from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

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


async def receive(ws, classifier=None):
    if ws.request.path != '/ws':
        return await ws.close(1008, 'Unknown path')
    segmenter = None
    if classifier is not None:
        from .segmenter import Segmenter
        segmenter = Segmenter(classifier)
    count, last = 0, -1
    try:
        async for packet in ws:
            timestamp, features = decode(packet)
            if timestamp <= last:
                continue
            last = timestamp
            count += 1
            if count == 1 or count % 60 == 0:
                await ws.send('received' if segmenter is None else 'recognizing')
                print(f'Receiver accepted {count} frames of {len(features)} features', flush=True)
            if segmenter is not None:
                phrase = await asyncio.to_thread(segmenter.feed,timestamp,features)
                if phrase:
                    candidates = [{'gloss':label,'score':round(score,4)} for label,score in phrase]
                    print('Unconfirmed:', ' '.join(f'{label} ({score:.2f})' for label,score in phrase),flush=True)
                    await ws.send(json.dumps({'type':'draft','words':candidates}))
    except ValueError:
        await ws.close(1007, 'Invalid landmark packet')
    except ConnectionClosed:
        pass


def listener(port=5173, model_path=MODEL):
    classifier = None
    if model_path and Path(model_path).is_file():
        from .segmenter import Classifier
        classifier = Classifier(model_path)
        print('Loaded sign classifier with',len(classifier.labels),'classes',flush=True)
    else:
        print('No trained sign model. Landmark transport only.',flush=True)

    async def handle(ws):
        await receive(ws,classifier)

    return serve(handle,'127.0.0.1',8000,compression=None,max_size=PACKET.size,
                 origins=[f'http://{host}:{port}' for host in ('localhost','127.0.0.1')])


async def main():
    async with listener():
        await asyncio.Future()


if __name__ == '__main__':
    asyncio.run(main())
