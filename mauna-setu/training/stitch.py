"""Join isolated recordings into one continuous stream with transition frames.

Used only to benchmark the segmenter before a signer has recorded real continuous phrases. A stitched
sequence has realistic gaps but not realistic co-articulation, so its error rate is reported separately
from the rate on genuine continuous recordings and never replaces it.
"""
import numpy as np

from recognizer.normalize import check, resample

REST_Y = .95        # wrist height (image y, downwards) when the hands are resting low


def rest_row(template):
    """A frame with both hands out of view and the pose wrists low, like the hands-down pose."""
    row = np.array(template,dtype=np.float32,copy=True)
    row[0] = row[1] = 0
    row[4:4+3*42] = 0
    for wrist in (49,50):
        row[4+3*wrist+1] = REST_Y
    return row


def bridge(a,b,frames):
    """frames interpolated rows strictly between rows a and b. Coordinates blend only where both are visible."""
    pair = resample(np.stack([a,b]),frames+2)
    return pair[1:-1]


def stitch(clips,rng,gap=(5,12),lead=6,tail=25,jitter=.002):
    """Return one (frames, 253) stream: rest, clip, transition, clip ..., ramp to rest, rest."""
    if not clips:
        raise ValueError('Need at least one clip')
    clips = [check(c) for c in clips]
    rest = rest_row(clips[0][0])
    parts = [np.repeat(rest[None],lead,axis=0)]
    previous = rest
    for index,clip in enumerate(clips):
        count = int(rng.integers(gap[0],gap[1]+1)) if index else 4
        parts.append(bridge(previous,clip[0],count))
        parts.append(clip)
        previous = clip[-1]
    parts.append(bridge(previous,rest,6))
    parts.append(np.repeat(rest[None],tail,axis=0))
    stream = np.concatenate(parts).astype(np.float32)
    coords = stream[:,4:]
    visible = np.repeat(stream[:,:4],[63,63,33,90],axis=1)
    coords += rng.normal(0,jitter,coords.shape).astype(np.float32)*visible
    return stream
