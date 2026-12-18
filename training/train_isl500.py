"""Fit hand-only prototypes for ISL500. Never invent pose/face landmarks."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import hashlib
import json
import re
import shutil
import time
import urllib.request
import urllib.parse

import h5py
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
CACHE=ROOT/'data/external/isl500'
MODEL=ROOT/'models/isl500'
REPO='ISL500/ISL-DATA'
# Published paths under Landmarks/MediaPipe, checked in the file browser.
PILOT={
 1:['Absent__session126__clip029.h5','Accept__session112__clip000.h5',
    'Accident__session118__clip015.h5','Head__session114__clip006.h5','Pain__session102__clip019.h5'],
 2:['Absent__session138__clip002.h5','Accept__session111__clip031.h5',
    'Accident__session109__clip006.h5','Head__session119__clip002.h5','Pain__session11__clip015.h5']
}

def seed():
    for user,names in PILOT.items():
        for name in names:
            source=Path.home()/'Downloads'/name
            target=CACHE/f'ISL_DATA_USER{user:03}'/name
            if source.is_file() and not target.exists():
                target.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(source,target)

def label(name):
    stem=name.split('__session')[0]
    return re.split(r'_user\d+_',stem,flags=re.I)[-1].strip().upper().replace(' ','-')

def read(path):
    with h5py.File(path,'r') as f:
        if not isinstance(f.get('intermediate',getlink=True),h5py.HardLink):
            raise ValueError('Unexpected HDF5 layout')
        d=f['intermediate']
        if d.shape[1:]!=(2,21,3) or not (5<=len(d)<=3000) or d.dtype.kind!='f':
            raise ValueError('Unexpected landmark array')
        return np.asarray(d,dtype='float32')

def embed(a):
    # Preserve motion and position alongside hand shape. Zero is an absent hand.
    valid=np.isfinite(a).all((2,3)) & (np.abs(a).sum((2,3))>0)
    idx=np.flatnonzero(valid.any(1))
    if len(idx)<5:
        raise ValueError('Too few hand frames')
    t=np.rint(np.linspace(idx[0],idx[-1],24)).astype(int)
    seen=valid[t]
    xyz=np.where(seen[:,:,None,None],a[t],0.)
    wrist=xyz[:,:,:1]
    local=xyz-wrist
    palm=np.linalg.norm(local[:,:,9],axis=-1)
    local/=np.maximum(.025,palm)[:,:,None,None]
    xy=(wrist[:,:,0,:2]-.5)*seen[:,:,None]
    frame=np.column_stack([seen*1.5,xy.reshape(24,-1)*5,
                            np.clip(local,-3,3).reshape(24,-1)*.25])
    # Pool short windows to reduce timing sensitivity.
    return frame.reshape(8,3,-1).mean(1).ravel().astype('float32')

def prototypes(items,labels):
    return np.stack([np.mean([v for _,w,v in items if w==k],axis=0) for k in labels])

def rank(x,centres):
    return np.argsort(np.sum((centres-x)**2,axis=1))

def predict(raw,folder=MODEL):
    with np.load(folder/'hands.npz',allow_pickle=False) as f:
        return f['labels'][rank(embed(raw),f['centres'])].tolist()

def train(cache=CACHE,folder=MODEL):
    records=[]
    seen=set()
    failures=[]
    for path in sorted(cache.glob('ISL_DATA_USER*/*.h5')):
        user=int(path.parent.name[-3:])
        if user>13:  # Reserve 14 and 15 for a future final test.
            continue
        try:
            a=read(path)
            digest=hashlib.sha256(a.tobytes()).hexdigest()
            if digest in seen:
                continue
            v=embed(a)
            seen.add(digest)
            records.append((user,label(path.name),v))
        except (OSError,ValueError,KeyError) as e:
            failures.append([str(path.relative_to(cache)),str(e)])
    users=sorted({u for u,_,_ in records})
    if len(users)<2:
        raise ValueError('Need two distinct ISL500 signers')
    # Pilot uses leave-one-signer-out. Larger cohorts use fixed users 12/13.
    folds=[[u] for u in users] if len(users)<5 else [[12,13]]
    scores=[]
    for held in folds:
        fit=[r for r in records if r[0] not in held]
        val=[r for r in records if r[0] in held]
        common=sorted({w for _,w,_ in fit}&{w for _,w,_ in val})
        if len(common)<2:
            continue
        centres=prototypes(fit,common)
        for u,w,x in val:
            if w in common:
                scores.append(dict(signer=u,actual=w,prediction=common[rank(x,centres)[0]]))
    final=[r for r in records if len(users)<5 or r[0]<12]
    labels=sorted({w for _,w,_ in final})
    if len(labels)<2:
        raise ValueError('Too few labels')
    folder.mkdir(exist_ok=True,parents=True)
    centres=prototypes(final,labels)
    np.savez_compressed(folder/'hands.npz',centres=centres,labels=np.array(labels))
    report=dict(source=REPO,method='temporal hand prototypes',users=users,
        training_clips=len(final),counts=dict(Counter(w for _,w,_ in final)),
        split='leave-one-signer-out then refit' if len(users)<5 else 'users 1-11 train, 12-13 validation',
        common_label_predictions=scores,
        validation_top1=sum(s['actual']==s['prediction'] for s in scores)/len(scores) if scores else None,
        excluded=failures,test_used=False)
    (folder/'metrics.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    print(len(labels),'labels',len(final),'training clips',len(scores),'cross-signer predictions',
          report['validation_top1'])

def fetch(user,words):
    prefix=f'Landmarks/MediaPipe/ISL_DATA_USER{user:03}'
    url=f'https://huggingface.co/api/datasets/{REPO}/tree/main/{prefix}?limit=1000'
    while url:
        if urllib.parse.urlsplit(url).hostname!='huggingface.co':
            raise ValueError('Invalid page host')
        with urllib.request.urlopen(url,timeout=45) as response:
            rows=json.load(response)
            link=re.search(r'<([^>]+)>;\s*rel="next"',response.headers.get('Link',''))
            url=link[1] if link else None
        for item in rows:
            path=item['path']
            name=path.split('/')[-1]
            if not path.startswith(prefix+'/') or not re.fullmatch(r"[\w .,'()-]+\.h5",name):
                continue
            if words and label(name) not in words:
                continue
            dest=CACHE/f'ISL_DATA_USER{user:03}'/name
            if dest.is_file() and dest.stat().st_size==item['size']:
                continue
            dest.parent.mkdir(parents=True,exist_ok=True)
            tmp=dest.with_suffix('.part')
            href=f'https://huggingface.co/datasets/{REPO}/resolve/main/'+urllib.parse.quote(path)
            for attempt in range(4):
                try:
                    with urllib.request.urlopen(href,timeout=60) as f:
                        data=f.read(4_000_001)
                    if len(data)!=item['size'] or len(data)>4_000_000:
                        raise ValueError('Incomplete HDF5 file')
                    sha=item.get('lfs',{}).get('oid')
                    if sha and hashlib.sha256(data).hexdigest()!=sha:
                        raise ValueError('Checksum mismatch')
                    tmp.write_bytes(data)
                    read(tmp)
                    tmp.replace(dest)
                    break
                except (OSError,ValueError):
                    if attempt==3:
                        raise
                    time.sleep(2**attempt)
    print('Fetched user',user,flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--fetch',choices=['clinical','all'])
    args=parser.parse_args()
    seed()
    if args.fetch:
        words={w for group in json.loads((ROOT/'data/clinical_signs.json').read_text(encoding='utf-8-sig')).values() for w in group}
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(lambda n:fetch(n,words if args.fetch=='clinical' else None),range(1,16)))
    train()
