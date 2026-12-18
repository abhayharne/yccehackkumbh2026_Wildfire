"""Prepare verified INCLUDE archives as they arrive and train cumulative five-ZIP rounds."""
import argparse
from collections import Counter
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import zipfile

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'data/include'
WORK = BASE / 'progressive'
spec = importlib.util.spec_from_file_location('include_download', BASE / 'download.py')
download = importlib.util.module_from_spec(spec)
spec.loader.exec_module(download)
QUEUE = [line.split() for line in download.FILES.splitlines()]


def manifest():
    entries = {}
    for split in ('train', 'val', 'test'):
        for line in (BASE / 'splits' / f'include_{split}.txt').read_text(encoding='utf-8-sig').splitlines():
            path = PurePosixPath(line.strip())
            if path.is_absolute() or '..' in path.parts or ':' in str(path) or len(path.parts) < 3:
                raise ValueError(f'Unsafe manifest path: {path}')
            key = str(path).casefold()
            if key in entries:
                raise ValueError(f'Duplicate official path: {path}')
            entries[key] = (path, split)
    return entries


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(value, indent=2), encoding='utf-8')
    tmp.replace(path)


class VideoDetector:
    """Use the stable offline Holistic solution with the shared landmark layout."""
    def __init__(self):
        import mediapipe as mp
        self.detector = mp.solutions.holistic.Holistic(model_complexity=1, refine_face_landmarks=False)

    def __call__(self, bgr, _ms):
        import cv2
        from training.landmarks import features
        h, w = bgr.shape[:2]
        if max(h, w) > 640:
            scale = 640/max(h, w)
            bgr = cv2.resize(bgr, (round(w*scale), round(h*scale)), interpolation=cv2.INTER_AREA)
        result = self.detector.process(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
        points = {}
        for name in ('left_hand_landmarks', 'right_hand_landmarks', 'pose_landmarks', 'face_landmarks'):
            value = getattr(result, name, None)
            points[name] = list(value.landmark) if value is not None else []
        return features(SimpleNamespace(**points))

    def close(self):
        self.detector.close()


def archive_extract(archive, checksum, entries, receipt):
    import cv2
    import numpy as np
    from training.landmarks import validate
    sys.path.insert(0, str(ROOT / 'training'))
    from extract_keypoints import extract
    from recognizer.normalize import normalize
    if not download.valid(archive, checksum):
        raise ValueError(f'Archive checksum mismatch: {archive.name}')
    print('Extracting landmarks:', archive.name, flush=True)
    results = {'archive': archive.name, 'clips': [], 'failed': [], 'unmatched': 0}
    with zipfile.ZipFile(archive) as z, tempfile.TemporaryDirectory(dir=WORK) as d:
        for member in z.infolist():
            if member.is_dir() or not member.filename.lower().endswith(('.mp4', '.mov', '.avi', '.mkv', '.m4v')):
                continue
            parts = PurePosixPath(member.filename.replace(chr(92), '/')).parts
            matched = next((entries[key] for i in range(len(parts)-2)
                            if (key := '/'.join(parts[i:]).casefold()) in entries), None)
            if matched is None:
                results['unmatched'] += 1
                continue
            path, split = matched
            if split == 'test':
                continue  # Preserve official test data for the final evaluation.
            dest = WORK / 'keypoints' / split / (str(path) + '.npy')
            tmp = dest.with_suffix('.tmp.npy')
            video = Path(d) / ('video' + path.suffix)
            try:
                if not dest.exists():
                    with z.open(member) as src, video.open('wb') as out:
                        shutil.copyfileobj(src, out)
                    tmp.unlink(missing_ok=True)
                    extract(video, tmp, factory=VideoDetector)
                    rows = validate(np.load(tmp, allow_pickle=False))
                    normalize(rows)
                    tmp.replace(dest)
                else:
                    normalize(validate(np.load(dest, allow_pickle=False)))
                label = 'INCLUDE/' + re.sub(r'^\d+\.\s*', '', path.parts[1]).strip().upper()
                results['clips'].append({'path': str(path), 'split': split, 'label': label})
            except (ValueError, RuntimeError, OSError, cv2.error) as exc:
                results['failed'].append({'path': str(path), 'error': str(exc)})
            finally:
                video.unlink(missing_ok=True)
                tmp.unlink(missing_ok=True)
            n = len(results['clips']) + len(results['failed'])
            if n % 10 == 0:
                print(archive.name, n, 'processed;', len(results['failed']), 'excluded', flush=True)
    write_json(receipt, results)
    print(archive.name, len(results['clips']), 'usable train/validation clips;',
          len(results['failed']), 'excluded;', results['unmatched'], 'unmatched videos', flush=True)


def fit_round(count, epochs):
    import numpy as np
    from training.train import train
    from recognizer.segmenter import Classifier
    receipts = [json.loads((WORK / 'receipts' / (n + '.json')).read_text(encoding='utf-8'))
                for n, _, _ in QUEUE[:count]]
    seen = {}
    records = {'train': [], 'val': []}
    duplicates = 0
    # Discover duplicate landmark clips across partitions before fitting.
    for rec in receipts:
        for item in rec['clips']:
            path, split, label = item['path'], item['split'], item['label']
            rows = np.load(WORK / 'keypoints' / split / (path + '.npy'), allow_pickle=False)
            digest = hashlib.sha256(rows.tobytes()).hexdigest()
            if digest in seen:
                duplicates += 1
                continue
            seen[digest] = split
            records[split].append((rows, label, path))
    eligible = set(x[1] for x in records['train']) & set(x[1] for x in records['val'])
    train_set = [(x, y) for x, y, _ in records['train'] if y in eligible]
    val_set = [(x, y, p) for x, y, p in records['val'] if y in eligible]
    if len(eligible) < 2:
        raise ValueError('Need at least two signs with both official training and validation clips')
    print(f'Round {count}: {len(eligible)} signs, {len(train_set)} train, {len(val_set)} validation', flush=True)
    output = WORK / 'rounds' / f'{count:02d}' / 'signs.onnx'
    # Retrain on all accumulated clips, so newly added classes do not erase prior training.
    train(train_set, [(x, y) for x, y, _ in val_set], output, epochs=epochs)
    classifier = Classifier(output)
    predictions = []
    for rows, label, path in val_set:
        ranked = [name for name, _ in classifier.ranked(rows)]
        predictions.append({'path': path, 'label': label, 'top1': ranked[0] == label, 'top3': label in ranked})
    anchor_path = WORK / 'anchor.json'
    if not anchor_path.exists():
        write_json(anchor_path, [p['path'] for p in predictions])
    anchor = set(json.loads(anchor_path.read_text(encoding='utf-8')))
    fixed = [p for p in predictions if p['path'] in anchor]
    result = {'archives': count, 'classes': len(eligible), 'train_clips': len(train_set),
              'validation_clips': len(predictions),
              'validation_top1': sum(p['top1'] for p in predictions)/len(predictions),
              'validation_top3': sum(p['top3'] for p in predictions)/len(predictions),
              'fixed_validation_clips': len(fixed),
              'fixed_validation_expected': len(anchor),
              'fixed_validation_top1': sum(p['top1'] for p in fixed)/len(fixed) if fixed else None,
              'excluded_train_only_labels': sorted(set(y for _, y, _ in records['train']) - eligible),
              'excluded_duplicate_clips': duplicates,
              'landmark_failures': sum(len(r['failed']) for r in receipts),
              'unmatched_videos': sum(r['unmatched'] for r in receipts),
              'landmark_extractor': 'MediaPipe Solutions Holistic, shared feature layout, max 640px',
              'test_used': False}
    write_json(output.parent / 'metrics.json', result)
    print('VALIDATION RESULTS:', json.dumps(result), flush=True)


def watch(folder, epochs, batch_size, once):
    entries = manifest()
    WORK.mkdir(parents=True, exist_ok=True)
    receipts = WORK / 'receipts'
    receipts.mkdir(exist_ok=True)
    python = ROOT / '.venv/Scripts/python.exe'
    if not python.exists():
        raise FileNotFoundError('Set up the Paddle training virtual environment')
    boundaries = set(range(batch_size, len(QUEUE)+1, batch_size)) | {len(QUEUE)}
    while True:
        count = 0
        for name, _, checksum in QUEUE:
            receipt = receipts / (name + '.json')
            archive = folder / name
            if not receipt.exists():
                if not archive.is_file():
                    break
                archive_extract(archive, checksum, entries, receipt)
            count += 1
            if count in boundaries and not (WORK / 'rounds' / f'{count:02d}' / 'metrics.json').exists():
                env = dict(os.environ, OMP_NUM_THREADS='1', MKL_NUM_THREADS='1')
                subprocess.run([str(python), '-u', '-m', 'training.progressive_include',
                                '--fit', str(count), '--epochs', str(epochs)], cwd=ROOT, env=env, check=True)
        if count == len(QUEUE) or once:
            return
        print(f'{count}/{len(QUEUE)} archives processed. Waiting for the next verified ZIP.', flush=True)
        time.sleep(60)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--folder', type=Path, default=download.DEST)
    parser.add_argument('--epochs', type=int, default=20)
    parser.add_argument('--batch-size', type=int, default=5, help='Archives per training round')
    parser.add_argument('--once', action='store_true', help='Process current archives and exit')
    parser.add_argument('--fit', type=int)
    args = parser.parse_args()
    if args.epochs < 1 or args.batch_size < 1:
        parser.error('Positive epochs and batch size are required')
    if args.fit:
        fit_round(args.fit, args.epochs)
    else:
        watch(args.folder, args.epochs, args.batch_size, args.once)
