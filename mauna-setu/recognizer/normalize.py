"""Shared transformation of v1 MediaPipe rows for training and streaming."""
import numpy as np

FRAMES = 32
RAW = 253
FEATURES = 4 + 2*(83+42)*3
GROUPS = np.repeat(np.arange(4), [21,21,11,30])
# Order follows web/src/layout.json. Swap both left/right labels and anatomical pairs.
MIRROR = np.r_[21:42, 0:21,
               42+np.array([0,2,1,4,3,6,5,8,7,10,9]),
               53+np.array([9,8,7,6,5,4,3,2,1,0,16,15,14,17,12,11,10,13,18,19,
                            24,23,22,21,20,27,26,25,28,29])]


def check(rows):
    a = np.asarray(rows, dtype=np.float32)
    if a.ndim!=2 or not len(a) or a.shape[1]!=RAW or not np.isfinite(a).all():
        raise ValueError('Expected finite (frames, 253) raw features')
    if not np.isin(a[:,:4],[0,1]).all():
        raise ValueError('Invalid visibility flags')
    return a


def resample(rows, length=FRAMES, positions=None):
    """Linear time interpolation within visibility runs. Never morph a hand into zero."""
    a = check(rows)
    t = np.linspace(0,len(a)-1,length) if positions is None else np.asarray(positions)
    lo = np.floor(t).astype(int)
    hi = np.minimum(lo+1,len(a)-1)
    near = np.rint(t).astype(int)
    out = a[near].copy()
    mask = (a[lo,:4]*a[hi,:4])[:,GROUPS,None].astype(bool)
    xyz = a[:,4:].reshape(-1,83,3)
    interp = xyz[lo]+(xyz[hi]-xyz[lo])*(t-lo)[:,None,None]
    out[:,4:] = np.where(mask,interp,xyz[near]).reshape(len(t),-1)
    return out


def mirror(rows):
    a = check(rows)
    out = a.copy()
    out[:,[0,1]] = a[:,[1,0]]
    points = a[:,4:].reshape(-1,83,3)[:,MIRROR].copy()
    points[:,:,0] = 1-points[:,:,0]
    out[:,4:] = (points*out[:,GROUPS,None]).reshape(len(a),-1)
    return out


def augment(rows, rng):
    """Training only. Vary timing with a piecewise speed change and frame drops."""
    a = check(rows).copy()
    if rng.random()<0.5:
        a = mirror(a)
    drop = rng.random(len(a))<0.08
    drop[[0,-1]]=False
    a = a[~drop]
    speed = rng.uniform(0.8,1.2)
    end = len(a)-1
    t = np.interp(np.arange(len(a)),[0,end/2,end],[0,end*speed/2,end])
    a = resample(a,positions=t)
    angle = rng.uniform(-0.10,0.10)
    c,s = np.cos(angle),np.sin(angle)
    xyz = a[:,4:].reshape(-1,83,3)
    xyz[:,:,:2] -= 0.5
    xyz[:] = (xyz @ np.array([[c,s,0],[-s,c,0],[0,0,1]]))*rng.uniform(.9,1.1)
    xyz[:,:,:2] += 0.5
    xyz *= a[:,GROUPS,None]
    return a


def canonical(rows, center=True):
    """Return flags and shoulder-relative positions. Undefined frames are masked.

    center=False keeps raw image coordinates. It exists only for the ablation study."""
    a = check(rows)
    xyz = a[:,4:].reshape(-1,83,3).copy()
    if not center:
        return a[:,:4], xyz*a[:,GROUPS,None]
    shoulder = xyz[:,45:47]
    midpoint = shoulder.mean(axis=1)
    width = np.linalg.norm(shoulder[:,0,:2]-shoulder[:,1,:2],axis=1)
    valid = (width>=0.025) & (a[:,2]==1)
    flags = a[:,:4]*valid[:,None]
    # Hand, face and pose depths have separate origins. Use the wrist and nose
    # for depth in those groups, shoulder midpoint for body depth.
    xyz[:,:21,2] -= xyz[:,0:1,2].copy()
    xyz[:,21:42,2] -= xyz[:,21:22,2].copy()
    xyz[:,53:,2] -= xyz[:,71:72,2].copy()
    xyz[:,42:53,2] -= midpoint[:,None,2]
    xyz[:,:,:2] -= midpoint[:,None,:2]
    xyz /= np.where(valid,width,1)[:,None,None]
    xyz *= flags[:,GROUPS,None]
    return flags,xyz


def normalize(rows, *, local=True, velocity=True, center=True):
    flags,xyz = canonical(resample(rows),center)
    if flags[:,2].mean()<0.5 or not flags[:,:2].any():
        raise ValueError('Insufficient shoulder or hand landmarks')
    hands = xyz[:,:42].reshape(FRAMES,2,21,3)
    fingers = (hands-hands[:,:,:1]).reshape(FRAMES,42,3)
    if not local:
        fingers.fill(0)
    pos = np.concatenate([xyz,fingers],axis=1)
    visible = flags[:,np.r_[GROUPS,GROUPS[:42]]]
    delta = np.zeros_like(pos)
    if velocity:
        delta[1:] = np.diff(pos,axis=0)*(visible[1:]*visible[:-1])[:,:,None]
    return np.column_stack([flags,pos.reshape(FRAMES,-1),delta.reshape(FRAMES,-1)]).astype(np.float32)
