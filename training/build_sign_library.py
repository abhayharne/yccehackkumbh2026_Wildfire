"""Build the avatar sign library from local landmark recordings.

Each gloss gets one representative recording (the medoid of its clips), converted
to a body frame: origin between the shoulders, one unit = shoulder width,
x to the viewer's right, y up and z towards the viewer.

Sources, in order of preference:
  INCLUDE keypoints  full holistic layout (pose and both hands, 25 fps)
  ISL500 HDF5        hands only; the shoulders are estimated from palm size and
                     a per-signer nose position, and the browser solves the arms

Run:  python -m training.build_sign_library
Out:  web/avatar/signs/index.json and one JSON file per gloss
"""
import argparse
import glob
import json
import re
from pathlib import Path

import numpy as np

from training.train_isl500 import embed, label, read

ROOT = Path(__file__).resolve().parents[1]
INCLUDE = ROOT/'data/include/progressive/keypoints'
ISL500 = ROOT/'data/external/isl500'
OUT = ROOT/'web/avatar/signs'

INCLUDE_ASPECT = 1080/1920   # INCLUDE videos are 1920x1080 at 25 fps
ISL500_ASPECT = 720/1280     # Assumed 16:9; no source videos are stored locally
SW_PER_PALM = 3.94           # Median shoulder width / (wrist to middle knuckle), from INCLUDE
NOSE_ABOVE = 0.61            # Nose height above the shoulder midpoint, in shoulder widths
POSE_DEPTH = 0.12            # MediaPipe pose depth is exaggerated (median 1.1 shoulder widths); compress it
HAND_DEPTH = 0.36            # Default forward wrist distance when no pose is available
MAX_CANDIDATES = 24
SCALE = 1000                 # Store coordinates as integers in thousandths of a shoulder width


def key(name):
    """'66. Sunday' -> 'SUNDAY', 'How are you' -> 'HOW-ARE-YOU', 'R2_HEAD' -> 'HEAD'."""
    name = re.sub(r'^\d+\.\s*', '', name)
    name = re.sub(r'\(.*?\)', '', name)
    name = re.sub(r'^R\d+_', '', name.strip(), flags=re.I)
    return re.sub(r'[^A-Z0-9]+', '-', name.upper()).strip('-')


# ---------- loading ----------

def include_clips():
    clips = {}
    for path in sorted(glob.glob(str(INCLUDE/'*'/'*'/'*'/'*.npy'))):
        clips.setdefault(key(Path(path).parent.name), []).append(('include', Path(path)))
    return clips


def isl500_clips():
    clips = {}
    for path in sorted(ISL500.glob('ISL_DATA_USER*/*.h5')):
        clips.setdefault(key(label(path.name)), []).append(('isl500', path))
    return clips


def hands_of(source, path):
    """Return (T,2,21,3) hand landmarks in image units with zeros for absent hands."""
    if source == 'isl500':
        a = read(path)
        return np.nan_to_num(a)
    a = np.load(path)
    h = np.zeros((len(a), 2, 21, 3), 'float32')
    for k in (0, 1):
        on = a[:, k] > 0
        h[on, k] = a[on, 4+63*k:4+63*(k+1)].reshape(-1, 21, 3)
    return h


# ---------- body frame ----------

def present(h):
    return np.abs(h).sum((-1, -2)) > 0


def calibrate_isl500():
    """Per signer: median nose position, found from the index fingertip in NOSE clips."""
    noses = {}
    for user_dir in sorted(ISL500.glob('ISL_DATA_USER*')):
        tips = []
        for path in [q for q in user_dir.glob('*.h5') if key(label(q.name)) == 'NOSE']:
            try:
                h = hands_of('isl500', path)
            except (OSError, ValueError):
                continue
            on = present(h)
            for k in (1, 0):
                if on[:, k].sum() < 5:
                    continue
                tip = h[on[:, k], k, 8]
                tips.append(tip[np.argmin(tip[:, 1])][:2])
                break
        if tips:
            noses[user_dir.name] = np.median(tips, 0)
    return noses


def smooth(x, mask):
    """[1,2,1]/4 filter along time, ignoring absent frames."""
    out = x.copy()
    for t in range(1, len(x)-1):
        if mask[t-1] and mask[t] and mask[t+1]:
            out[t] = (x[t-1] + 2*x[t] + x[t+1]) / 4
    return out


def fill_gaps(x, mask, limit=10):
    """Linearly interpolate interior gaps of at most `limit` frames."""
    x, mask = x.copy(), mask.copy()
    idx = np.flatnonzero(mask)
    for a, b in zip(idx[:-1], idx[1:]):
        if 1 < b-a <= limit+1:
            for t in range(a+1, b):
                w = (t-a)/(b-a)
                x[t] = (1-w)*x[a] + w*x[b]
                mask[t] = True
    return x, mask


def convert(source, path, noses):
    hands = hands_of(source, path)
    T = len(hands)
    on = present(hands)
    pose = None
    if source == 'include':
        a = np.load(path)
        r = INCLUDE_ASPECT
        pmask = a[:, 2] > 0
        if pmask.sum() < 5:
            raise ValueError('no pose')
        pose = a[:, 130:163].reshape(-1, 11, 3) * [1, r, 1]
        L, R = pose[pmask, 3], pose[pmask, 4]
        centre = np.median((L+R)/2, 0)
        sw = float(np.median(np.linalg.norm((L-R)[:, :2], axis=1)))
    else:
        r = ISL500_ASPECT
        scaled = hands*[1, r, 1]
        palms = np.linalg.norm(scaled[..., 9, :2]-scaled[..., 0, :2], axis=-1)[on]
        if len(palms) < 5:
            raise ValueError('Too few hand frames')
        sw = float(np.median(palms))*SW_PER_PALM
        nose = noses.get(path.parent.name)
        if nose is None:
            nose = np.median(list(noses.values()), 0) if noses else np.array([.5, .3])
        centre = np.array([nose[0], nose[1]*r + NOSE_ABOVE*sw, 0.])
    if sw < 1e-3:
        raise ValueError('degenerate scale')

    def body(p):  # image units (aspect-corrected) -> body frame
        q = np.empty_like(p)
        q[..., 0] = (p[..., 0]-centre[0])/sw
        q[..., 1] = -(p[..., 1]-centre[1])/sw
        q[..., 2] = -(p[..., 2])/sw
        return q

    hs = hands*[1, r, 1]
    wrist = np.zeros((T, 2, 3))
    local = np.zeros((T, 2, 21, 3))
    for k in (0, 1):
        w = body(hs[:, k, 0])
        if pose is not None:
            pz = -(pose[:, 7+k, 2] - (pose[:, 3, 2]+pose[:, 4, 2])/2)/sw
            w[:, 2] = np.clip(POSE_DEPTH*pz, .05, .8)
        else:
            w[:, 2] = HAND_DEPTH
        wrist[:, k] = w
        local[:, k] = body(hs[:, k]) - body(hs[:, k, :1])

    # Trim leading and trailing frames with no hand above the rest zone.
    raised = on & (wrist[..., 1] > -1.45)
    active = np.flatnonzero(raised.any(1))
    if len(active) < 5:
        raise ValueError('Too few hand frames')
    a, b = max(0, active[0]-3), min(T, active[-1]+4)
    wrist, local, on = wrist[a:b], local[a:b], on[a:b]

    frames = [[0, 0, 0, 0] for _ in range(b-a)]
    for k in (0, 1):
        x = np.concatenate([wrist[:, k], local[:, k].reshape(len(local), -1)], 1)
        x, m = fill_gaps(x, on[:, k])
        x = smooth(x, m)
        for t in range(len(x)):
            if m[t]:
                frames[t][k] = np.rint(x[t]*SCALE).astype(int).tolist()

    if pose is not None:
        p = body(pose[a:b])
        pm = (np.load(path)[a:b, 2] > 0)
        for t in range(len(p)):
            if not pm[t]:
                continue
            el = p[t, [5, 6]].copy()
            el[:, 2] = np.clip(POSE_DEPTH*el[:, 2], -.3, .8)
            frames[t][2] = np.rint(el.ravel()*SCALE).astype(int).tolist()
            nose_, le, re_ = p[t, 0], p[t, 1], p[t, 2]
            mid = (le+re_)/2
            span = max(np.linalg.norm((le-re_)[:2]), 1e-3)
            yaw = float(np.clip((nose_[0]-mid[0])/span*1.6, -.8, .8))
            pitch = float(np.clip((mid[1]-nose_[1])/span, -1, 1.5))
            roll = float(np.arctan2(le[1]-re_[1], le[0]-re_[0]))
            frames[t][3] = [round(yaw*SCALE), round(pitch*SCALE), round(roll*SCALE)]
        # Head angles relative to this clip's median keep nods and shakes, drop the camera tilt.
        heads = np.array([f[3] for f in frames if f[3]])
        if len(heads):
            med = np.median(heads, 0)
            for f in frames:
                if f[3]:
                    f[3] = np.rint(np.array(f[3])-med).astype(int).tolist()
    fps = 25 if source == 'include' else 30
    return dict(fps=fps, body=pose is not None, frames=frames)


def rest_template():
    """Median relaxed hand shape (wrist-relative, palm length 1) from hands resting low in INCLUDE."""
    shapes = {0: [], 1: []}
    for path in sorted(glob.glob(str(INCLUDE/'*'/'*'/'*'/'*.npy')))[::2]:
        a = np.load(path)
        r = INCLUDE_ASPECT
        if (a[:, 2] > 0).sum() < 5:
            continue
        pose = a[:, 130:163].reshape(-1, 11, 3)*[1, r, 1]
        sw = np.median(np.linalg.norm((pose[:, 3]-pose[:, 4])[:, :2], axis=1))
        cy = np.median((pose[:, 3, 1]+pose[:, 4, 1])/2)
        for k in (0, 1):
            on = (a[:, k] > 0) & (a[:, 2] > 0)
            h = a[on, 4+63*k:4+63*(k+1)].reshape(-1, 21, 3)*[1, r, 1]
            low = -(h[:, 0, 1]-cy)/sw < -1.4
            for q in h[low]:
                loc = (q-q[0])*[1, -1, -1]
                palm = np.linalg.norm(loc[9])
                if palm > 1e-4:
                    shapes[k].append(loc/palm)
    out = {}
    for k, name in ((0, 'l'), (1, 'r')):
        if shapes[k]:
            out[name] = np.rint(np.median(shapes[k], 0).ravel()*SCALE).astype(int).tolist()
    return out


def medoid(items):
    """Pick the clip whose hand embedding is closest to all others of the same gloss."""
    vecs, keep = [], []
    for item in items[:MAX_CANDIDATES]:
        try:
            vecs.append(embed(hands_of(*item)).ravel())
            keep.append(item)
        except (OSError, ValueError):
            continue
    if not keep:
        return []
    v = np.stack(vecs)
    d = ((v[:, None]-v[None])**2).sum(-1).sum(1)
    return [keep[i] for i in np.argsort(d)]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--out', type=Path, default=OUT)
    ap.add_argument('--only', nargs='*', help='Limit to these glosses (for quick checks)')
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    noses = calibrate_isl500() if ISL500.exists() else {}
    print('ISL500 nose calibration', {k: v.round(3).tolist() for k, v in noses.items()})
    inc, isl = include_clips(), isl500_clips()
    glosses = sorted(set(inc) | set(isl))
    if args.only:
        glosses = [g for g in glosses if g in {key(x) for x in args.only}]
    index, failed = {}, []
    for gloss in glosses:
        # Full-body recordings first, then hands-only.
        done = False
        for items in (inc.get(gloss, []), isl.get(gloss, [])):
            for source, path in medoid(items):
                try:
                    sign = convert(source, path, noses)
                except (OSError, ValueError, KeyError):
                    continue
                sign.update(gloss=gloss, source=source, clip=path.name)
                (args.out/f'{gloss}.json').write_text(json.dumps(sign, separators=(',', ':')))
                index[gloss] = dict(source=source, body=sign['body'], frames=len(sign['frames']), fps=sign['fps'])
                done = True
                break
            if done:
                break
        if not done:
            failed.append(gloss)
    (args.out/'index.json').write_text(json.dumps(dict(version=1, scale=SCALE, rest=rest_template() if INCLUDE.exists() else {}, signs=index), indent=0))
    full = sum(v['body'] for v in index.values())
    print(f'{len(index)} signs written to {args.out} ({full} full-body, {len(index)-full} hands-only); '
          f'{len(failed)} skipped: {failed[:20]}')


if __name__ == '__main__':
    main()
