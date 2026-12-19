"""Turn reviewed single-sign videos into clinical keypoint clips. Only keypoints are saved, never video.

Run with the recording environment (it has MediaPipe):
    .venv-record\\Scripts\\python.exe -m training.import_videos --map training\\patient_videos.json

The map file lists one entry per video: {"signer": "S01", "label": "HEAD", "video": "C:/path/Head.mp4"}.
Signers follow the project protocol (S01-S03 train, S04 validation, S05 test).

Landmarks come from the same stable MediaPipe Holistic extractor that produced the INCLUDE and CSLTR
clips (progressive_include.VideoDetector). The newer Tasks API aborts the whole process on frames where
a hand is missing, which is common in short single-sign clips.

Portrait phone clips are converted to the 16:9 landscape geometry that INCLUDE and the live
webcam use. The trainer ignores image aspect ratio, so without this conversion the vertical axis
would look about three times too long compared with every other clip.
"""
import argparse
import hashlib
import json
from pathlib import Path

import cv2
import numpy as np

from training.landmarks import ROOT, validate, save
from training.progressive_include import VideoDetector

CLINICAL = ROOT/'data/clinical'
SIGNS = {x for group in json.loads((ROOT/'data/clinical_signs.json').read_text(encoding='utf-8-sig')).values() for x in group}
SIGNERS = {'S01', 'S02', 'S03', 'S04'}   # S05 is the held-out test signer and is recorded separately
TARGET = (1920, 1080)                    # Geometry of the INCLUDE videos and the 16:9 live camera
LOG = CLINICAL/'import_log.json'


def to_landscape(rows, width, height):
    """Re-express normalized x, y and z as if the same pixels sat in a 1920x1080 frame."""
    out = np.array(rows, dtype='<f4')
    xyz = out[:, 4:].reshape(len(out), -1, 3)
    present = np.abs(xyz).sum(-1, keepdims=True) > 0
    sx, sy = width/TARGET[0], height/TARGET[1]
    scaled = xyz.copy()
    scaled[..., 0] = 0.5+(xyz[..., 0]-0.5)*sx
    scaled[..., 1] = 0.5+(xyz[..., 1]-0.5)*sy
    scaled[..., 2] = xyz[..., 2]*sx          # MediaPipe depth shares the horizontal scale
    out[:, 4:] = np.where(present, scaled, 0).reshape(len(out), -1)
    return out


ROTATIONS = [None, cv2.ROTATE_90_CLOCKWISE, cv2.ROTATE_90_COUNTERCLOCKWISE, cv2.ROTATE_180]


def upright(rows):
    """True when the nose sits above the shoulders and the shoulder line is closer to horizontal."""
    pose = rows[rows[:, 2] == 1, 4:].reshape(-1, 83, 3)
    if len(pose) < max(2, 0.5*len(rows)):
        return False
    nose, left, right = pose[:, 42], pose[:, 45], pose[:, 46]
    above = ((left[:, 1]+right[:, 1])/2 > nose[:, 1]).mean()
    level = (np.abs(left[:, 0]-right[:, 0]) > np.abs(left[:, 1]-right[:, 1])).mean()
    return bool(above >= 0.9 and level >= 0.9)


def turn(frame, code):
    return frame if code is None else cv2.rotate(frame, code)


def find_rotation(video, factory):
    """Phone and editor exports often carry a stale rotation tag, and OpenCV builds disagree about
    honouring it. Try each orientation on a few frames and keep the one where the person is upright."""
    capture = cv2.VideoCapture(str(video))
    try:
        total = capture.get(cv2.CAP_PROP_FRAME_COUNT)
        samples = []
        for q in (0.3, 0.5, 0.7):
            capture.set(cv2.CAP_PROP_POS_FRAMES, int(total*q))
            ok, frame = capture.read()
            if ok:
                samples.append(frame)
    finally:
        capture.release()
    for code in ROTATIONS:
        detector = factory()
        try:
            rows = np.array([detector(turn(f, code), 0) for f in samples])
        finally:
            detector.close()
        if len(rows) and upright(rows):
            return code
    raise ValueError('Could not find an orientation where the person is upright')


def extract(video, factory):
    code = find_rotation(video, factory)
    capture = cv2.VideoCapture(str(video))
    detector = factory()
    try:
        fps = capture.get(cv2.CAP_PROP_FPS)
        if not capture.isOpened() or not np.isfinite(fps) or fps <= 0:
            raise ValueError('Cannot decode video')
        rows, width, height = [], 0, 0
        while True:
            ok, bgr = capture.read()
            if not ok:
                break
            bgr = turn(bgr, code)
            height, width = bgr.shape[:2]
            rows.append(detector(bgr, len(rows)*1000/fps))
        expected = capture.get(cv2.CAP_PROP_FRAME_COUNT)
        if expected > 0 and len(rows) < expected*0.95:
            raise ValueError('Truncated clip')
        rows = validate(rows)
        if not upright(rows):
            raise ValueError('Person is not upright through the clip. Check the video.')
        return to_landscape(rows, width, height), (width, height, fps)
    finally:
        capture.release()
        detector.close()


ALIASES = {'STOMOCH': 'STOMACH', 'THANKS': 'THANK-YOU', 'BREATHING': 'BREATHE-DIFFICULT'}
VIDEO = ('.mp4', '.mov', '.avi', '.mkv', '.m4v', '.webm')


def sign_of(stem):
    """'Head (2)' -> HEAD, 'pain1' -> PAIN, 'thank you' -> THANK-YOU. None when it is not a known sign."""
    import re
    plain = re.sub(r'[^A-Z]+', '', re.sub(r'\(.*?\)', '', stem.upper()))
    plain = ALIASES.get(plain, plain)
    return next((x for x in SIGNS if x.replace('-', '') == plain.replace('-', '')), None)


def folder_entries(folder):
    """folder/<person>/<Sign name>.mp4. Person folders are used in name order as S01, S02, S03."""
    people = sorted(d for d in Path(folder).iterdir() if d.is_dir())
    if not 1 <= len(people) <= 3:
        raise SystemExit('Put the videos in 1 to 3 person folders, for example Person1, Person2, Person3')
    entries = []
    for signer, person in zip(('S01', 'S02', 'S03'), people):
        for video in sorted(person.iterdir()):
            if video.suffix.lower() not in VIDEO:
                continue
            label = sign_of(video.stem)
            if label:
                entries.append(dict(signer=signer, label=label, video=str(video)))
            else:
                print('SKIPPED', video.name, '- file name is not one of the clinical signs')
    return entries


def main():
    cli = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    source = cli.add_mutually_exclusive_group(required=True)
    source.add_argument('--map', type=Path)
    source.add_argument('--folder', type=Path, help='Person folders of videos named after the sign')
    args = cli.parse_args()
    entries = folder_entries(args.folder) if args.folder else json.loads(args.map.read_text(encoding='utf-8-sig'))
    log = json.loads(LOG.read_text(encoding='utf-8')) if LOG.exists() else {}
    saved, review = 0, []
    for item in entries:
        signer, label, video = item['signer'], item['label'].upper(), Path(item['video'])
        if signer not in SIGNERS or label not in SIGNS:
            raise SystemExit(f'Unknown signer or sign in {item}')
        if not video.is_file():
            review.append((video.name, 'file not found'))
            continue
        digest = hashlib.sha256(video.read_bytes()).hexdigest()
        if digest in log:
            print('already imported', video.name, '->', log[digest]['clip'])
            continue
        try:
            rows, (w, h, fps) = extract(video, VideoDetector)
        except (ValueError, OSError, cv2.error) as err:
            review.append((video.name, str(err)))
            continue
        target = CLINICAL/signer/label
        n = 1+max((int(p.stem) for p in target.glob('*.npy') if p.stem.isdigit()), default=0)
        path = save(target/f'{n:03}.npy', rows)
        log[digest] = dict(clip=str(path.relative_to(ROOT)).replace('\\', '/'), signer=signer, label=label, source=video.name,
                           frames=len(rows), size=f'{w}x{h}', fps=fps,
                           hands=[round(float(rows[:, 0].mean()), 2), round(float(rows[:, 1].mean()), 2)],
                           pose=round(float(rows[:, 2].mean()), 2), face=round(float(rows[:, 3].mean()), 2))
        print(f'{signer} {label:8} {len(rows):3} frames  left hand {rows[:, 0].mean():.0%} right hand {rows[:, 1].mean():.0%} '
              f'pose {rows[:, 2].mean():.0%} face {rows[:, 3].mean():.0%}  <- {video.name}')
        saved += 1
    LOG.parent.mkdir(parents=True, exist_ok=True)
    LOG.write_text(json.dumps(log, indent=1), encoding='utf-8')
    print(f'{saved} clips saved.')
    for name, why in review:
        print('REVIEW', name, why)


if __name__ == '__main__':
    main()
