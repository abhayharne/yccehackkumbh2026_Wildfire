"""One shared sign vocabulary across the patient clips, INCLUDE and ISL500.

Videos of the same sign are linked by name: case, spaces, hyphens and ISL500's R2_ prefix are ignored
(GOOD MORNING = GOODMORNING = GOOD-MORNING). ISL500 contributes only signs that also appear in INCLUDE, in
the patient clips or in data/clinical_signs.json, so every extra video is linked to a sign we care about.
Name linking assumes one English word means one sign; train_unified.py tests that assumption by checking
how well a model trained on one dataset recognises another.

ISL500 stores hands only, but the shared model needs shoulders to place a hand on the body. They are
estimated from palm size and each signer's nose position (found from their NOSE clips), following the
proportions measured on INCLUDE. These are approximations, not measurements.
"""
import glob
import json
import re
from collections import defaultdict
from pathlib import Path

import numpy as np

from recognizer.normalize import check, normalize
from training.train_isl500 import label as isl500_label, read as isl500_read

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT/'data'
PATIENT = ['S01', 'S02', 'S03']
ASPECT = 1080/1920            # Height over width of the 16:9 frames used by INCLUDE and the live camera
SW_PER_PALM = 3.94            # Shoulder width over wrist-to-middle-knuckle length, median on INCLUDE
ISL500_SKIP_ELBOW = 0.3       # Elbows hang this far (shoulder widths) below the shoulder-to-wrist midpoint
HAND_PAD = 3                  # Frames kept around the first and last visible hand


def key(name):
    return re.sub(r'[^A-Z0-9]+', '', re.sub(r'^R\d+_', '', name.upper()))


def clean(name):
    name = re.sub(r'\(.*?\)', '', re.sub(r'^(\d+\.\s*|R\d+_)', '', name))
    return re.sub(r'[^A-Z0-9]+', '-', name.upper()).strip('-')


def clinical_vocabulary():
    groups = json.loads((DATA/'clinical_signs.json').read_text(encoding='utf-8-sig')).values()
    return [x for g in groups for x in g]


class Clip:
    """A labelled recording. Rows are the 253-wide MediaPipe layout used everywhere else."""
    __slots__ = ('rows', 'key', 'source', 'group', 'name')

    def __init__(self, rows, key_, source, group, name):
        self.rows, self.key, self.source, self.group, self.name = rows, key_, source, group, name


def load_patient():
    clips = []
    for path in sorted(glob.glob(str(DATA/'clinical/S0*/*/*.npy'))):
        p = Path(path)
        if p.parent.parent.name in PATIENT:
            clips.append(Clip(check(np.load(p)), key(p.parent.name), 'patient', p.parent.parent.name, p.parent.name))
    return clips


def load_include():
    clips = []
    for split in ('train', 'val'):
        for path in sorted(glob.glob(str(DATA/f'include/progressive/keypoints/{split}/*/*/*.npy'))):
            p = Path(path)
            try:
                rows = check(np.load(p))
                normalize(rows)
            except ValueError:
                continue
            clips.append(Clip(rows, key(clean(p.parent.name)), 'include', split, clean(p.parent.name)))
    return clips


def body_template(clips):
    """Median pose-point offsets from the shoulder midpoint, in shoulder widths, measured on full-body clips."""
    offsets = []
    for c in clips:
        a = c.rows[c.rows[:, 2] == 1]
        if len(a) == 0:
            continue
        pose = a[:, 4:].reshape(-1, 83, 3)[:, 42:53]
        left, right = pose[:, 3], pose[:, 4]
        width = np.linalg.norm((left-right)[:, :2], axis=1)
        ok = width > 0.03
        mid = (left+right)/2
        offsets.append(((pose-mid[:, None])/width[:, None, None])[ok])
    return np.median(np.concatenate(offsets), axis=0)          # (11, 3)


def nose_positions(root=DATA/'external/isl500'):
    """Per ISL500 signer: where the nose is in the image, from the highest fingertip in NOSE clips."""
    noses = {}
    for user in sorted(root.glob('ISL_DATA_USER*')):
        tips = []
        for path in user.glob('*.h5'):
            if key(isl500_label(path.name)) != 'NOSE':
                continue
            try:
                h = isl500_read(path)
            except (OSError, ValueError):
                continue
            on = np.abs(h).sum((2, 3)) > 0
            for k in (1, 0):
                if on[:, k].sum() >= 5:
                    tip = h[on[:, k], k, 8]
                    tips.append(tip[np.argmin(tip[:, 1])][:2])
                    break
        if tips:
            noses[user.name] = np.median(tips, 0)
    return noses


def isl500_rows(hands, nose, template):
    """(T,2,21,3) hands -> (T,253) rows with estimated pose; the face stays absent."""
    present = np.abs(hands).sum((2, 3)) > 0
    seen = np.flatnonzero(present.any(1))
    if len(seen) < 5:
        raise ValueError('Too few hand frames')
    lo, hi = max(seen[0]-HAND_PAD, 0), min(seen[-1]+HAND_PAD+1, len(hands))
    hands, present = hands[lo:hi], present[lo:hi]
    palm = np.linalg.norm((hands[..., 9, :2]-hands[..., 0, :2])*[1, ASPECT], axis=-1)[present]
    width = SW_PER_PALM*float(np.median(palm))
    if not np.isfinite(width) or width < 0.03:
        raise ValueError('Implausible hand size')
    mid = np.array([nose[0], nose[1], 0.])-template[0]*width      # Put the template's nose on the signer's nose
    T = len(hands)
    xyz = np.zeros((T, 83, 3), '<f4')
    xyz[:, :21], xyz[:, 21:42] = hands[:, 0], hands[:, 1]
    pose = np.broadcast_to(mid+template*width, (T, 11, 3)).copy()
    for hand, (elbow, wrist, shoulder) in enumerate(((5, 7, 3), (6, 8, 4))):
        on = present[:, hand]
        pose[on, wrist, :2] = hands[on, hand, 0, :2]
        reach = (pose[on, shoulder, :2]+pose[on, wrist, :2])/2
        pose[on, elbow, :2] = reach+[0, ISL500_SKIP_ELBOW*width]
    xyz[:, 42:53] = pose
    rows = np.zeros((T, 253), '<f4')
    rows[:, 0], rows[:, 1], rows[:, 2] = present[:, 0], present[:, 1], 1
    rows[:, 4:] = xyz.reshape(T, -1)
    return check(rows)


def load_isl500(wanted, template):
    noses = nose_positions()
    fallback = np.median(list(noses.values()), 0)
    clips, skipped = [], []
    for path in sorted(glob.glob(str(DATA/'external/isl500/ISL_DATA_USER*/*.h5'))):
        p = Path(path)
        k = key(isl500_label(p.name))
        if k not in wanted:
            continue
        try:
            rows = isl500_rows(isl500_read(p), noses.get(p.parent.name, fallback), template)
            normalize(rows)
        except (OSError, ValueError):
            skipped.append(p.name)
            continue
        clips.append(Clip(rows, k, 'isl500', p.parent.name[-3:], isl500_label(p.name)))
    return clips, skipped


def build():
    """Return (clips, vocabulary, skipped). Vocabulary maps key -> display name, sorted by key."""
    patient, include = load_patient(), load_include()
    template = body_template(include)
    wanted = {c.key for c in patient}|{c.key for c in include}|{key(x) for x in clinical_vocabulary()}
    isl500, skipped = load_isl500(wanted, template)
    clips = patient+include+isl500
    names = defaultdict(set)
    for x in clinical_vocabulary():
        names[key(x)].add(x)
    for c in include:
        names[c.key].add(c.name)
    for c in patient+isl500:
        names[c.key].add(clean(c.name))
    vocabulary = {k: sorted(names[k], key=lambda n: ('-' not in n, n))[0] for k in sorted({c.key for c in clips})}
    return clips, vocabulary, skipped
