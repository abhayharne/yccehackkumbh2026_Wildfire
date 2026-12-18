"""ISL-CSLTR v1, DOI 10.17632/kcmpdxky7p.1. Read just the annotated sentence frames."""
from pathlib import Path
import argparse, csv, hashlib, io, json, re, struct, zlib, os
from concurrent.futures import ProcessPoolExecutor
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'data'/'external'/'csltr'

def entries(fp):
    # Local headers allow processing the complete frame section during a download.
    while True:
        hdr=fp.read(30)
        if len(hdr)!=30 or hdr[:4]!=b'PK\x03\x04':
            raise ValueError('Missing ZIP frame section. Resume the download.')
        flags,method,crc,n,raw,l,e=struct.unpack('<HH4xIIIHH',hdr[6:])
        name=fp.read(l).decode('utf-8')
        fp.read(e)
        if '/Frames_Word_Level/' in name:
            return
        if flags & 9 or method not in (0,8) or max(n,raw)>32_000_000:
            raise ValueError('Unexpected ZIP entry: '+name)
        data=fp.read(n)
        if method==8:
            data=zlib.decompress(data,-15)
        if len(data)!=raw or zlib.crc32(data)!=crc:
            raise ValueError('Bad ZIP entry: '+name)
        yield name,data

def natural(name):
    return [int(x) if x.isdigit() else x.lower() for x in re.split(r'(\d+)',name)]

def key(s):
    return ' '.join(re.findall('[a-z0-9]+',s.lower().replace('collegeschool','college school')))

def groups(fp):
    mapping={}
    prev=None
    frames=[]
    for name,data in entries(fp):
        if name.endswith('sign glosses.csv'):
            reader=csv.reader(io.StringIO(data.decode('utf-8-sig')))
            next(reader)
            for sentence,gloss in reader:
                mapping[key(sentence)]=re.findall('[A-Z0-9]+',gloss.upper())
        if '/Frames_Sentence_Level/' not in name or not name.lower().endswith('.jpg'):
            continue
        _,_,sentence,variant,file=name.split('/')
        current=(key(sentence),variant)
        if current!=prev and frames:
            yield prev,mapping.get(prev[0]),frames
            frames=[]
        prev=current
        frames.append((file,data))
    if frames:
        yield prev,mapping.get(prev[0]),frames

def init_worker():
    import cv2
    from training.progressive_include import VideoDetector
    global detector
    cv2.setNumThreads(1)
    detector=VideoDetector()

def process(job):
    import cv2
    from recognizer.normalize import normalize
    (sentence,variant),gloss,frames=job
    digest=hashlib.sha256()
    frames=sorted(frames,key=lambda x:natural(x[0]))
    for _,data in frames:
        digest.update(data)
    tag=digest.hexdigest()
    record=dict(sentence=sentence,variant=variant,gloss=gloss,id=tag,frames=len(frames))
    target=OUT/(tag+'.npy')
    if not gloss:
        return dict(record,error='missing gloss')
    try:
        if not target.is_file():
            detector.detector.reset()
            rows=[]
            for _,data in frames:
                image=cv2.imdecode(np.frombuffer(data,np.uint8),cv2.IMREAD_COLOR)
                if image is None:
                    raise ValueError('invalid JPEG')
                rows.append(detector(image,0))
            rows=np.asarray(rows,dtype=np.float32)
            normalize(rows)
            if len(rows)<len(gloss)+sum(a==b for a,b in zip(gloss,gloss[1:])):
                raise ValueError('insufficient frames for CTC')
            tmp=target.with_suffix('.tmp'+str(os.getpid()))
            with tmp.open('wb') as f:
                np.save(f,rows,allow_pickle=False)
            tmp.replace(target)
        else:
            normalize(np.load(target,allow_pickle=False))
    except ValueError as exc:
        return dict(record,error=str(exc))
    return record

def extract(path,workers):
    OUT.mkdir(exist_ok=True,parents=True)
    records=[]
    from collections import deque
    queue=deque()
    def consume():
        records.append(queue.popleft().result())
        if len(records)%20==0:
            print(len(records),'sequences,',sum('error' in r for r in records),'excluded',flush=True)
            save(records,'progress.json')
    with path.open('rb') as fp, ProcessPoolExecutor(workers, initializer=init_worker) as pool:
        for job in groups(fp):
            queue.append(pool.submit(process,job))
            if len(queue)>=workers*2:
                consume()
        while queue:
            consume()
    save(records,'manifest.json')
    print(len(records),'sequences completed',flush=True)

def save(records,name):
    temp=OUT/(name+'.tmp')
    temp.write_text(json.dumps(records,indent=1),encoding='utf8')
    temp.replace(OUT/name)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('archive',type=Path)
    parser.add_argument('--workers',type=int,default=2)
    args=parser.parse_args()
    extract(args.archive,args.workers)
