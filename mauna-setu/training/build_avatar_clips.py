"""Build the signing avatar's motion library from recorded landmark sequences.

The avatar replays real recorded signs: for every sign the most typical recording (the medoid across
all available takes) is centred on the shoulders, scaled to a fixed shoulder width, resampled and
saved. No new motion is invented. Run after recording with:

    python -m training.build_avatar_clips
    python -m training.build_avatar_clips --signers S01 S02 S03

The output web/src/avatar/clips.json is git-ignored because landmark sequences can reveal a
volunteer's movement style. Share it only with the consent of the people who recorded.
"""
import argparse
import json
from pathlib import Path

import numpy as np

from recognizer.normalize import GROUPS, check, resample

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data/clinical'
OUT = ROOT / 'web/src/avatar/clips.json'
SIGNS = [s for names in json.loads((ROOT / 'data/clinical_signs.json').read_text(encoding='utf-8')).values()
         for s in names]
SHOULDER_WIDTH = 0.30      # in units of the square avatar canvas
CENTRE = (0.5, 0.58)
FPS = 30


def prepare(rows, aspect, frames):
    """Return (frames, 4 flags + 83*2 canonical x,y) for one recording or raise ValueError."""
    a = check(rows)
    hands = (a[:, 0] + a[:, 1]) > 0
    if (a[:, 2] == 1).mean() < .8 or hands.mean() < .4:
        raise ValueError('upper body or hands often missing')
    live = np.flatnonzero(hands)
    a = a[live[0]:live[-1] + 1]
    if len(a) < 8:
        raise ValueError('too short')
    xyz = a[:, 4:].reshape(-1, 83, 3)
    shoulders = xyz[a[:, 2] == 1][:, 45:47, :2] * (aspect, 1)
    width = float(np.linalg.norm(shoulders[:, 0] - shoulders[:, 1], axis=1).mean())
    if width < .02:
        raise ValueError('shoulders too close together')
    middle = shoulders.mean(axis=(0, 1))
    xy = (xyz[:, :, :2] * (aspect, 1) - middle) * (SHOULDER_WIDTH / width) + CENTRE
    packed = np.zeros((len(a), 253), dtype=np.float32)
    packed[:, :4] = a[:, :4]
    body = np.zeros_like(xyz)
    body[:, :, :2] = xy * a[:, GROUPS, None]
    packed[:, 4:] = body.reshape(len(a), -1)
    out = resample(packed, frames)
    points = out[:, 4:].reshape(frames, 83, 3)[:, :, :2].copy()
    visible = out[:, GROUPS].astype(bool)
    # A light 3-tap smoothing where a point is visible in three consecutive frames.
    both = visible[:-2] & visible[1:-1] & visible[2:]
    smooth = .25 * points[:-2] + .5 * points[1:-1] + .25 * points[2:]
    points[1:-1] = np.where(both[:, :, None], smooth, points[1:-1])
    return out[:, :4], points


def distance(a, b):
    (fa, pa), (fb, pb) = a, b
    both = (fa[:, GROUPS] * fb[:, GROUPS]).astype(bool)
    if not both.any():
        return np.inf
    gap = np.linalg.norm(pa - pb, axis=2)[both].mean()
    return float(gap + .5 * (fa != fb).mean())


def medoid(items):
    if len(items) <= 2:
        return 0
    totals = [sum(distance(a, b) for b in items if b is not a) for a in items]
    return int(np.argmin(totals))


def build(data=DATA, out=OUT, signers=None, aspect=4 / 3, frames=40):
    data, out = Path(data), Path(out)
    clips, report = {}, dict(built=[], missing=[], skipped=[], takes={})
    for sign in SIGNS:
        takes = []
        for folder in sorted(data.glob(f'*/{sign}')):
            if signers and folder.parent.name not in signers:
                continue
            for path in sorted(folder.glob('*.npy')):
                try:
                    takes.append(prepare(np.load(path, allow_pickle=False), aspect, frames))
                except (ValueError, OSError) as error:
                    report['skipped'].append(f'{path.relative_to(data)}: {error}')
        if not takes:
            report['missing'].append(sign)
            continue
        flags, points = takes[medoid(takes)]
        row = np.concatenate([flags, points.reshape(frames, -1)], axis=1)
        clips[sign] = [round(float(v), 3) for v in row.ravel()]
        report['built'].append(sign)
        report['takes'][sign] = len(takes)
    if clips:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(dict(version=1, aspect=1.0, fps=FPS, frames=frames,
                                       width=4 + 83 * 2, clips=clips), separators=(',', ':')), encoding='utf-8')
    return report


def main():
    cli = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    cli.add_argument('--signers', nargs='*', help='Only use these signer IDs (default: all)')
    cli.add_argument('--aspect', type=float, default=4 / 3, help='Recording width/height (default 4/3)')
    cli.add_argument('--frames', type=int, default=40)
    args = cli.parse_args()
    report = build(signers=set(args.signers) if args.signers else None, aspect=args.aspect, frames=args.frames)
    for line in report['skipped'][:20]:
        print('Skipped', line)
    print(f"Built {len(report['built'])} of {len(SIGNS)} signs.")
    if report['missing']:
        print('No recordings for:', ', '.join(report['missing']))
    if not report['built']:
        raise SystemExit('Nothing written. Record signs first (see ROUND_2.md).')
    print('Wrote', OUT)


if __name__ == '__main__':
    main()
