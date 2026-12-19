"""Cache a specific browser runtime and shared model so venue Wi-Fi is optional."""
import hashlib
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENDOR = ROOT / 'web/vendor'
BASE = 'https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.32/'
MODEL = 'holistic_landmarker.task'
MODEL_URL = ('https://storage.googleapis.com/mediapipe-models/holistic_landmarker/'
             'holistic_landmarker/float16/latest/' + MODEL)
THREE = 'three.module.min.js'
THREE_URL = 'https://cdn.jsdelivr.net/npm/three@0.170.0/build/' + THREE
FILES = ['vision_bundle.mjs'] + [
    f'wasm/vision_wasm{variant}_internal.{ext}' for variant in ('', '_nosimd') for ext in ('js','wasm')
]


def valid(path):
    if not path.is_file() or path.stat().st_size < 50000:
        return False
    with path.open('rb') as f:
        head = f.read(200)
    if path.suffix == '.task':
        return zipfile.is_zipfile(path)
    if path.suffix == '.wasm':
        return head.startswith(b'\0asm')
    return not head.lstrip().startswith(b'<')


def setup():
    for name in [MODEL,THREE]+FILES:
        target = VENDOR / name
        if valid(target):
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        print('Fetching', name, flush=True)
        tmp = target.with_name('pending-' + target.name)
        try:
            urllib.request.urlretrieve({MODEL:MODEL_URL,THREE:THREE_URL}.get(name,BASE+name), tmp)
            if not valid(tmp):
                raise ValueError('Incomplete download of ' + name)
            tmp.replace(target)
        finally:
            tmp.unlink(missing_ok=True)
    print('MediaPipe assets ready. Model SHA-256',hashlib.sha256((VENDOR/MODEL).read_bytes()).hexdigest())


if __name__ == '__main__':
    try:
        setup()
    except (OSError,ValueError) as err:
        raise SystemExit(f'Could not fetch tracking assets. Check internet access and retry. {err}')
