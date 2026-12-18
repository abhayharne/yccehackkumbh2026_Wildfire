"""Offline ISL500 benchmark. Use only complete local HDF5 files and preserve the live model."""
from pathlib import Path
import hashlib
import json
import numpy as np
from training.train_isl500 import CACHE, ROOT, embed, label, read

OUT = ROOT / 'models' / 'isl500-local'


def distance2(x, y):
    return np.maximum((x*x).sum(1)[:,None] + (y*y).sum(1)[None,:] - 2*(x@y.T), 0.)


def fit(x, y, classes):
    # Gaussian kernel ridge regression. Estimate bandwidth on the training fold only.
    distances = distance2(x, x)
    width = max(float(np.median(distances[::4,::4])) * .55, 1e-6)
    kernel = np.exp(-distances / width)
    kernel.flat[::len(kernel)+1] += .08
    targets = (y[:,None] == classes[None,:]).astype('float32')
    weights = np.linalg.solve(kernel, targets)
    if not np.isfinite(weights).all():
        raise ValueError('Invalid kernel weights')
    return dict(x=x, width=np.float32(width), weights=weights, labels=classes)


def scores(model, x):
    return np.exp(-distance2(x,model['x']) / model['width']) @ model['weights']


def predict(raw, path=OUT/'kernel.npz'):
    with np.load(path,allow_pickle=False) as model:
        order = np.argsort(-scores(model,embed(raw)[None])[0])
        return model['labels'][order].tolist()


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    rows, excluded, seen = [], [], set()
    paths = sorted(CACHE.glob('ISL_DATA_USER*/*.h5'))
    for p in paths:
        user = int(p.parent.name[-3:])
        if user >= 14:
            continue
        try:
            raw = read(p)
            digest = hashlib.sha256(raw.tobytes()).hexdigest()
            if digest in seen:
                raise ValueError('duplicate')
            rows.append((str(p.relative_to(CACHE)), user, label(p.name), embed(raw)))
            seen.add(digest)
        except (OSError, ValueError, KeyError) as exc:
            excluded.append([p.name,str(exc)])
    names, users, words, samples = zip(*rows)
    x, y, signers = np.stack(samples), np.array(words), np.array(users)
    print(len(x),'clips',len(set(words)),'classes',flush=True)
    folds = []
    totals = np.zeros((2,2),dtype=int)
    for user in sorted(set(users)):
        train = signers != user
        val = ~train & np.isin(y,y[train])
        common = np.intersect1d(y[train],y[val])
        train &= np.isin(y,common)
        if len(common)<2:
            continue
        model = fit(x[train],y[train],common)
        means = np.stack([x[train & (y==w)].mean(0) for w in common])
        results = [-distance2(x[val],means),scores(model,x[val])]
        counts = []
        for s in results:
            order = np.argsort(-s,axis=1)[:,:3]
            match = common[order] == y[val,None]
            counts.append([int(match[:,0].sum()),int(match.any(1).sum())])
        totals += counts
        folds.append(dict(held_signer=user,shared_labels=len(common),scored=int(val.sum()),
                          unavailable=int((~train & (signers==user) & ~val).sum()),
                          prototype_correct=counts[0],kernel_correct=counts[1]))
        print(folds[-1],flush=True)
    n = sum(f['scored'] for f in folds)
    if not n:
        raise ValueError('Insufficient shared labels across signers')
    final = fit(x,y,np.unique(y))
    np.savez(OUT/'kernel.npz',**final)
    # Verify that the exported weights and inference path reproduce in-memory ranking.
    first = read(CACHE/names[0])
    assert predict(first)[0] == final['labels'][scores(final,x[:1])[0].argmax()]
    result = dict(clips=len(x),labels=len(set(words)),excluded=excluded,scored=n,
                  split='leave one signer out on shared classes, then refit all local examples',
                  prototype_top1=totals[0,0]/n,prototype_top3=totals[0,1]/n,
                  kernel_top1=totals[1,0]/n,kernel_top3=totals[1,1]/n,folds=folds)
    (OUT/'kernel-metrics.json').write_text(json.dumps(result,indent=2),encoding='utf8')
    (OUT/'kernel-files.json').write_text(json.dumps(names,indent=1),encoding='utf8')
    print(result,flush=True)


if __name__=='__main__':
    main()
