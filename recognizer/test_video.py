r"""Recognise signs in video files with the live priority: reference videos first, then the dataset model.

    .\.venv\Scripts\python.exe -m recognizer.test_video "C:/Users/me/Downloads/Head (1).mp4" ...

Each file is treated as one sign. Keypoints are extracted with the recording environment
(.venv-record, which has MediaPipe), then matched here.
"""
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

from training.local_hands import scores
from training.train_phrases import embed
from .phrases import PhraseModel

ROOT = Path(__file__).resolve().parents[1]
RECORD = ROOT/'.venv-record/Scripts/python.exe'


def keypoints(video, folder):
    out = Path(folder)/(Path(video).stem+'.npy')
    done = subprocess.run([str(RECORD), '-m', 'training.extract_video', str(video), str(out)], cwd=ROOT,
                          capture_output=True, text=True)
    if done.returncode or not out.exists():
        tail = [x for x in done.stderr.splitlines() if 'Error' in x or 'error' in x][-1:]
        raise ValueError(tail[0] if tail else 'keypoint extraction failed')
    return np.load(out)


def recognise(model, rows):
    hit = model.reference.match(rows) if model.reference else None
    if hit:
        label, distance, ranked = hit
        return label, f'reference video (distance {distance:.2f}, next {ranked[1][0]} {ranked[1][1]:.2f})'
    hands = rows[:, 4:130].reshape(-1, 2, 21, 3)*rows[:, :2, None, None]
    values = scores(model.model, embed(hands)[None])[0]
    order = np.argsort(-values)[:3]
    why = 'no reference video close enough' if model.reference else 'no reference videos loaded'
    return model.dataset_labels[order[0]], (f'dataset model ({why}); top 3: ' +
                                            ', '.join(f'{model.dataset_labels[i]} {values[i]:.2f}' for i in order))


def main(files):
    model = PhraseModel()
    print(f'Reference videos: {model.reference.names if model.reference else "none"}; '
          f'dataset model: {len(model.dataset_labels)} signs\n')
    with tempfile.TemporaryDirectory() as tmp:
        for f in files:
            try:
                label, why = recognise(model, keypoints(f, tmp))
                print(f'{Path(f).name:22} -> {label:10} {why}', flush=True)
            except (ValueError, OSError) as err:
                print(f'{Path(f).name:22} -> could not read: {err}', flush=True)


if __name__ == '__main__':
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    main(sys.argv[1:])
