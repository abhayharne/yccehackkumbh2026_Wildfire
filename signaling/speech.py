"""Local speech to English for the doctor. Audio never leaves this laptop.

The browser records one utterance, decodes it to 16 kHz mono 16-bit PCM, sends
it over the /transcribe WebSocket in chunks, and receives English text.
Sending PCM avoids depending on an audio decoder library here. Whisper's translate task turns Hindi, Marathi
and other spoken languages into English; English speech comes back as English.

Model size: set MAUNA_WHISPER (tiny, base, small, medium). Default base, about 6 s per
sentence on a laptop CPU; small translates Hindi better but is roughly three times slower.
"""
import asyncio
import json
import os
import time
from pathlib import Path

import numpy as np
from websockets.exceptions import ConnectionClosed

MODEL_DIR = Path(__file__).resolve().parents[1] / 'models' / 'whisper'
RATE = 16000
MAX_BYTES = RATE * 2 * 90      # 90 seconds of 16-bit PCM
PROMPT = 'A doctor is speaking to a patient about symptoms, pain, medicine, tests and appointments.'
_model = None
_lock = asyncio.Lock()


def load():
    global _model
    if _model is None:
        from faster_whisper import WhisperModel
        name = os.environ.get('MAUNA_WHISPER', 'base')
        print(f'Loading Whisper {name} (the first run downloads it to {MODEL_DIR})', flush=True)
        _model = WhisperModel(name, device='cpu', compute_type='int8', cpu_threads=min(8, os.cpu_count() or 4),
                              download_root=str(MODEL_DIR))
    return _model


def transcribe(pcm: bytes):
    model = load()
    started = time.perf_counter()
    audio = np.frombuffer(pcm[:len(pcm)//2*2], dtype='<i2').astype(np.float32) / 32768
    segments, info = model.transcribe(audio, task='translate', beam_size=1,
                                      vad_filter=True, initial_prompt=PROMPT, condition_on_previous_text=False)
    text = ' '.join(s.text.strip() for s in segments).strip()
    return dict(text=text, language=info.language, confidence=round(info.language_probability, 2),
                seconds=round(time.perf_counter() - started, 1))


async def handle(ws):
    async def reply(kind, **fields):
        await ws.send(json.dumps({'type': kind, **fields}))
    try:
        audio = bytearray()
        async for message in ws:
            if isinstance(message, bytes):
                audio += message
                if len(audio) > MAX_BYTES:
                    return await reply('error', message='Recording too long. Keep it under 90 seconds.')
                continue
            packet = json.loads(message)
            if packet.get('type') == 'warm':
                async with _lock:
                    await asyncio.to_thread(load)
                await reply('ready')
            elif packet.get('type') == 'end':
                if len(audio) < RATE // 2:  # Under a quarter of a second
                    await reply('error', message='No speech recorded.')
                else:
                    async with _lock:
                        result = await asyncio.to_thread(transcribe, bytes(audio))
                    await reply('text', **result)
                audio = bytearray()
    except ImportError:
        await reply('error', message='Speech is not installed. Run: pip install faster-whisper')
    except (ValueError, ConnectionClosed):
        pass
    except Exception as err:  # Decoding or model errors should not crash the call server
        try:
            await reply('error', message=f'Could not transcribe: {err}')
        except ConnectionClosed:
            pass
