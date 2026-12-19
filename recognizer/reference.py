"""Reference videos first: match signing against the reviewed patient clips before the dataset model.

The clips in data/clinical/S01..S03 come from people signing a known word (file name = sign). A slice
of live signing that is close enough to one of them takes that clip's label. Anything else falls
through to the dataset-trained ranker. "Close enough" is a distance threshold set by
    python -m recognizer.reference --calibrate
which stores it in models/reference.json, measured so that only a small share of dataset clips of
OTHER signs are wrongly captured by a reference video.

Each frame is described by shoulder-relative wrist and elbow positions plus finger shape, scaled by
shoulder width, so where the person stands and how far they are from the camera do not matter.
Sequences are compared with dynamic time warping, which tolerates signing faster or slower than the
reference. Every reference is also stored mirrored, so a left-handed signer still matches.
"""
import argparse
import glob
import json
from pathlib import Path

import numpy as np

from .normalize import canonical, check, mirror, resample

ROOT = Path(__file__).resolve().parents[1]
CLIPS = ROOT/'data/clinical'
SETTINGS = ROOT/'models/reference.json'
SIGNERS = ('S01', 'S02', 'S03')
STEPS, BAND = 24, 6


def describe(rows):
    """(STEPS, F) per-frame description. Raises ValueError when shoulders are missing."""
    flags, xyz = canonical(resample(check(rows), STEPS))
    if flags[:, 2].mean() < 0.5 or not flags[:, :2].any():
        raise ValueError('Insufficient shoulder or hand landmarks')
    hands = xyz[:, :42].reshape(STEPS, 2, 21, 3)
    wrist = hands[:, :, 0].reshape(STEPS, -1)
    elbow = xyz[:, [47, 48]].reshape(STEPS, -1)
    shape = (hands-hands[:, :, :1]).reshape(STEPS, -1)
    return np.concatenate([wrist, 0.5*elbow, 0.5*flags[:, :2], 0.6*shape], 1).astype(np.float32)


def dtw(query, refs):
    """Banded DTW cost from one (T,F) query to every (T,F) reference in refs (R,T,F) at once."""
    # cost[i, j, r]: distance between query frame i and frame j of reference r
    cost = np.sqrt(((query[:, None, None]-refs.transpose(1, 0, 2)[None])**2).sum(-1))
    n = len(query)
    acc = np.full((n+1, n+1, len(refs)), np.inf, np.float32)
    acc[0, 0] = 0
    for i in range(1, n+1):
        for j in range(max(1, i-BAND), min(n, i+BAND)+1):
            acc[i, j] = cost[i-1, j-1]+np.minimum(np.minimum(acc[i-1, j], acc[i, j-1]), acc[i-1, j-1])
    return acc[n, n]/(2*n)


def load_clips(signers=SIGNERS):
    clips = []
    for path in sorted(glob.glob(str(CLIPS/'S0*'/'*'/'*.npy'))):
        p = Path(path)
        if p.parent.parent.name in signers:
            clips.append((p.parent.name, p.parent.parent.name, np.load(p)))
    return clips


class ReferenceMatcher:
    def __init__(self, clips=None, threshold=None, ratio=None):
        clips = load_clips() if clips is None else clips
        settings = json.loads(SETTINGS.read_text()) if SETTINGS.exists() else {}
        self.threshold = threshold if threshold is not None else settings.get('threshold')
        self.ratio = ratio if ratio is not None else settings.get('ratio', 1.0)
        refs, labels = [], []
        for label, _, rows in clips:
            for variant in (rows, mirror(rows)):
                try:
                    refs.append(describe(variant))
                    labels.append(label)
                except ValueError:
                    continue
        self.refs = np.stack(refs) if refs else np.zeros((0, STEPS, 1), np.float32)
        self.labels = np.array(labels)
        self.names = sorted(set(labels))

    @property
    def ready(self):
        return len(self.refs) > 0 and self.threshold is not None

    def nearest(self, rows):
        """[(label, distance)] for every reference sign, closest first."""
        d = dtw(describe(rows), self.refs)
        best = {}
        for label, dist in zip(self.labels, d):
            best[label] = min(best.get(label, np.inf), float(dist))
        return sorted(best.items(), key=lambda kv: kv[1])

    def decide(self, ranked):
        (label, d1), d2 = ranked[0], (ranked[1][1] if len(ranked) > 1 else np.inf)
        return label if d1 <= self.threshold and d1 <= self.ratio*d2 else None

    def match(self, rows):
        """(label, distance, ranked) when a reference video matches, else None."""
        if not self.ready:
            return None
        try:
            ranked = self.nearest(rows)
        except ValueError:
            return None
        label = self.decide(ranked)
        return (label, ranked[0][1], ranked) if label else None


def calibrate(false_accept=0.05):
    """Positives: each clip against the other two people only. Negatives: dataset clips of other signs.

    Live capture compares a reference video with one whole segment (hands up to hands down), so the
    threshold is set on whole clips.
    """
    from training import unified_data as U
    clips = load_clips()
    names = {label for label, _, _ in clips}
    positives = []
    for held in SIGNERS:
        m = ReferenceMatcher([c for c in clips if c[1] != held], threshold=np.inf)
        positives += [(label, signer, m.nearest(rows)) for label, signer, rows in clips if signer == held]
    full = ReferenceMatcher(clips, threshold=np.inf)
    include = U.load_include()
    isl500, _ = U.load_isl500({c.key for c in include}|{U.key(x) for x in U.clinical_vocabulary()},
                              U.body_template(include))
    negatives, same_word = [], []
    for c in include+isl500:
        try:
            ranked = full.nearest(c.rows)
        except ValueError:
            continue
        (same_word if c.name.upper() in names else negatives).append((c.name.upper(), ranked))

    best = None
    for ratio in (1.0, 0.95, 0.9, 0.85, 0.8, 0.75):
        gap = np.array([rk[0][1] if rk[0][1] <= ratio*rk[1][1] else np.inf for _, rk in negatives])
        t = float(np.quantile(gap, false_accept))
        m = ReferenceMatcher([], threshold=t, ratio=ratio)
        correct = sum(m.decide(rk) == lab for lab, _, rk in positives)
        wrong = sum(m.decide(rk) not in (None, lab) for lab, _, rk in positives)
        if best is None or (correct-2*wrong) > (best['correct']-2*best['wrong']):
            best = dict(threshold=t, ratio=ratio, correct=correct, wrong=wrong)
    m = ReferenceMatcher([], threshold=best['threshold'], ratio=best['ratio'])
    fa = np.mean([m.decide(rk) is not None for _, rk in negatives])
    closed = np.mean([rk[0][0] == lab for lab, _, rk in positives])
    print(f'Reference videos: {len(clips)} clips; signs {sorted(names)}')
    print(f'Threshold {best["threshold"]:.3f}, ratio {best["ratio"]}')
    print(f"Unseen person (that person's own videos removed), {len(positives)} clips: nearest sign right "
          f"{closed:.0%}; with the threshold: {best['correct']} matched correctly, {best['wrong']} wrongly, "
          f"{len(positives)-best['correct']-best['wrong']} passed to the dataset model")
    for held in SIGNERS:
        print(f'  {held}: ' + ', '.join(f'{lab}->{m.decide(rk) or "dataset"}' for lab, s, rk in positives if s == held))
    print(f'Dataset clips of OTHER signs ({len(negatives)}): wrongly taken by a reference video {fa:.1%}')
    sw = [(lab, m.decide(rk)) for lab, rk in same_word]
    print(f'Dataset clips of the SAME signs ({len(sw)}, other people and cameras): {sum(a == b for a, b in sw)} '
          f'matched correctly, {sum(b not in (None, a) for a, b in sw)} wrongly, {sum(b is None for _, b in sw)} passed on')
    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS.write_text(json.dumps(dict(threshold=best['threshold'], ratio=best['ratio'], false_accept_target=false_accept,
                                        basis='one whole sign segment', clips=len(clips), signs=sorted(names)), indent=1))
    print('Saved', SETTINGS)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    cli.add_argument('--calibrate', action='store_true')
    cli.add_argument('--false-accept', type=float, default=0.05)
    args = cli.parse_args()
    if args.calibrate:
        calibrate(args.false_accept)
