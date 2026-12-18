"""Fit the clinical sign ranker from local data only. Never read held-out volunteer folders."""
import hashlib
import json
from collections import Counter

import numpy as np

from training.local_hands import fit, scores
from training.train_isl500 import CACHE, ROOT, embed as hand_embedding, label, read

OUT = ROOT/'models'/'phrases'
MODEL = OUT/'clinical.npz'


def embed(raw):
    """Match live framing. Summarise finger extension and wrist travel across the clip."""
    visible = np.isfinite(raw).all((2,3)) & (np.abs(raw).sum((2,3))>0)
    raw = np.where(visible[:,:,None,None],raw,0.)
    keep = (visible & (raw[:,:,0,1]<.96)).any(1)
    raw, visible = raw[keep], visible[keep]
    base = hand_embedding(raw)
    features = [base]
    for i in (0,1):
        hand = raw[visible[:,i],i]
        if len(hand)<3:
            features.append(np.zeros(27))
            continue
        wrist = hand[:,0,:2]
        size = np.maximum(.025,np.linalg.norm(hand[:,9]-hand[:,0],axis=1))
        tip = hand[:,[4,8,12,16,20]]
        extension = np.linalg.norm(tip-hand[:,[2,5,9,13,17]],axis=2)/size[:,None]
        spread = np.linalg.norm(np.diff(tip,axis=1),axis=2)/size[:,None]
        shape = np.clip(np.column_stack([extension,spread]),0,2)
        features.extend([shape.mean(0)*2.4,shape.std(0)*2,
                         (wrist.mean(0)-.5)*7,wrist.std(0)*12,
                         (wrist.min(0)-.5)*4,(wrist.max(0)-.5)*4,
                         [len(hand)/len(raw)]])
    return np.concatenate(features).astype('float32')


def examples():
    groups = json.loads((ROOT/'data/clinical_signs.json').read_text(encoding='utf-8-sig'))
    vocabulary = {s for signs in groups.values() for s in signs}
    for path in sorted(CACHE.glob('ISL_DATA_USER*/*.h5')):
        if int(path.parent.name[-3:]) >= 14:
            continue
        name = label(path.name)
        if name == 'THANKYOU':
            name = 'THANK-YOU'
        if name in vocabulary:
            yield path, path.parent.name, name
    for signer in ('S01','S02','S03'):
        for path in sorted((ROOT/'data/clinical'/signer).glob('*/*.npy')):
            if path.parent.name in vocabulary and path.stem.isdigit():
                yield path, signer, path.parent.name


def load(path):
    if path.suffix == '.h5':
        return read(path)
    rows = np.load(path, allow_pickle=False)
    if rows.ndim != 2 or rows.shape[1] != 253:
        raise ValueError('Expected raw 253-feature landmark rows')
    return (rows[:,4:130].reshape(-1,2,21,3)*rows[:,:2,None,None]).astype('float32')


def main():
    rows, seen, skipped = [], set(), []
    for path, user, name in examples():
        try:
            raw = load(path)
            digest = hashlib.sha256(raw.tobytes()).digest()
            if digest in seen:
                continue
            rows.append((user, name, embed(raw)))
            seen.add(digest)
        except (OSError, KeyError, ValueError) as exc:
            skipped.append([str(path.relative_to(ROOT)), str(exc)])
    if not rows:
        raise SystemExit('No local clinical examples found.')
    users, labels, features = zip(*rows)
    people, y, x = np.array(users), np.array(labels), np.stack(features)
    folds = []
    for person in np.unique(people):
        train = people != person
        classes = np.unique(y[train])
        val = ~train & np.isin(y, classes)
        if not val.any() or len(classes)<2:
            continue
        model = fit(x[train], y[train], classes)
        pred = classes[np.argsort(-scores(model, x[val]),axis=1)[:,:3]]
        hit = pred == y[val,None]
        folds.append(dict(signer=str(person), scored=int(val.sum()), top1=int(hit[:,0].sum()),
                          top3=int(hit.any(1).sum()), unavailable=int((~train & ~val).sum())))
    n = sum(f['scored'] for f in folds)
    if not n:
        raise SystemExit('Need shared clinical signs from at least two signers.')
    result = dict(task='Isolated sign ranking, leave one signer out before final refit',
                  clips=len(rows), counts=Counter(labels), signers=Counter(users), folds=folds,
                  scored=n, top1=sum(f['top1'] for f in folds)/n,
                  top3=sum(f['top3'] for f in folds)/n, skipped=skipped)
    model = fit(x,y,np.unique(y))
    OUT.mkdir(parents=True, exist_ok=True)
    temp = OUT/'new.npz'
    np.savez(temp, **model)
    with np.load(temp,allow_pickle=False) as check:
        np.testing.assert_allclose(scores(check,x[:5]), scores(model,x[:5]))
    temp.replace(MODEL)
    (OUT/'metrics.json').write_text(json.dumps(result,indent=2),encoding='utf8')
    print(json.dumps(result,indent=2))


if __name__ == '__main__':
    main()
