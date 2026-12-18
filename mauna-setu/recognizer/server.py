"""Step 2 input only. No inference, video, or recording in the call."""
import asyncio
import math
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


async def receive(ws):
    if ws.request.path != '/ws':
        return await ws.close(1008, 'Unknown path')
    count, last = 0, -1
    try:
        async for packet in ws:
            timestamp, features = decode(packet)
            if timestamp <= last:
                continue
            last = timestamp
            count += 1
            if count == 1 or count % 60 == 0:
                await ws.send('received')
                print(f'Receiver accepted {count} frames of {len(features)} features', flush=True)
    except ValueError:
        await ws.close(1007, 'Invalid landmark packet')
    except ConnectionClosed:
        pass


def listener(port=5173):
    return serve(receive,'127.0.0.1',8000,compression=None,max_size=PACKET.size,
                 origins=[f'http://{host}:{port}' for host in ('localhost','127.0.0.1')])


async def main():
    async with listener():
        await asyncio.Future()


if __name__ == '__main__':
    asyncio.run(main())
