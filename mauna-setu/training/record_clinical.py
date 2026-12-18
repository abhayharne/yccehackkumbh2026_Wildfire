"""Local volunteer collection. Saves reviewed keypoints only, never camera video."""
import argparse
import json
import math
import time

import cv2

from landmarks import ROOT, Detector, validate, save

DATA = ROOT / 'data'
SIGNS = [x for group in json.loads((DATA/'clinical_signs.json').read_text(encoding='utf-8-sig')).values() for x in group]
PHRASES = {p['id']:p for p in json.loads((DATA/'phrases15.json').read_text(encoding='utf-8-sig'))}
SIGNERS = {'S01':'train','S02':'train','S03':'train','S04':'validation','S05':'test'}


def folder(signer, label, data=DATA):
    if signer not in SIGNERS:
        raise ValueError('Unknown signer')
    if label in PHRASES and signer=='S05':
        return data/'phrases'/signer/label
    if label not in SIGNS:
        raise ValueError('Only the held-out signer S05 records continuous phrases')
    return data/'clinical'/signer/label


def count(path):
    return sum(1 for p in path.glob('*.npy') if p.stem.isdigit())


def progress(data=DATA):
    for signer,split in SIGNERS.items():
        counts = [count(folder(signer,label,data)) for label in SIGNS]
        print(signer,split, sum(counts),'clips |', sum(n>=20 for n in counts),'of',len(SIGNS),'signs at 20+')
    print('Held-out phrases',sum(count(folder('S05',label,data))>0 for label in PHRASES),'of',len(PHRASES))


def collect(camera, detector, signer, label, target):
    path = folder(signer,label)
    prompt = label
    duration = 2
    if label in PHRASES:
        phrase = PHRASES[label]
        prompt = ' '.join(phrase['glosses'])+'  '+phrase['cue']
        duration = 6
    phase = 'ready'
    rows = []
    now = time.monotonic()
    completed = count(path)
    while completed<target:
        ok, image = camera.read()
        if not ok:
            raise RuntimeError('Camera disconnected')
        frame_time = time.monotonic()
        view = cv2.flip(image,1)
        if phase == 'countdown':
            left = 3-(frame_time-now)
            if left<=0:
                phase, now, rows = 'capture', frame_time, []
            else:
                text = 'Ready in '+str(math.ceil(left))
        if phase == 'capture':
            rows.append(detector(image,frame_time*1000))
            remaining = duration-(frame_time-now)
            text = f'SIGN NOW   {max(0,remaining):.1f}s    {len(rows)} frames'
            if remaining<=0:
                try:
                    validate(rows)
                    phase = 'review'
                except ValueError as e:
                    phase, issue = 'retry',str(e)
        if phase == 'review':
            text = f'{len(rows)} frames   S save if correct   R retry'
        if phase == 'retry':
            text = issue+'   R retry'
        if phase=='ready':
            text = 'SPACE start    Q quit'
        cv2.rectangle(view,(0,0),(view.shape[1],99),(35,40,32),-1)
        for y,line in [(24,f'{signer}  {completed+1}/{target}  [Q to quit]'),(54,prompt),(86,text)]:
            scale = min(.72,(view.shape[1]-30)/max(1,cv2.getTextSize(line,0,1,1)[0][0]))
            cv2.putText(view,line,(10,y),0,scale,(140,255,195) if y==54 else (255,255,255),1,cv2.LINE_AA)
        cv2.imshow('MAUNA Setu | Record keypoints',view)
        key = cv2.waitKey(1)&255
        if key in (27,ord('q')):
            return False
        if key==32 and phase=='ready' or key==ord('r') and phase in ('retry','review'):
            phase,now = 'countdown',time.monotonic()
        if key==ord('s') and phase=='review':
            n = 1+max((int(p.stem) for p in path.glob('*.npy') if p.stem.isdigit()),default=0)
            print('Saved',save(path/f'{n:03}.npy',rows))
            completed += 1
            phase = 'ready'
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--signer',choices=SIGNERS)
    parser.add_argument('--label',choices=SIGNS+list(PHRASES))
    parser.add_argument('--phrases',action='store_true')
    parser.add_argument('--progress',action='store_true')
    parser.add_argument('--consent',action='store_true',help='Confirm the volunteer agreed to local keypoint collection')
    parser.add_argument('--target',type=int)
    parser.add_argument('--camera',type=int,default=0)
    args = parser.parse_args()
    if args.progress:
        return progress()
    if not args.signer or not args.consent:
        parser.error('Provide --signer and --consent after obtaining permission')
    if args.label and args.phrases:
        parser.error('Use --label or --phrases')
    labels = [args.label] if args.label else list(PHRASES) if args.phrases else SIGNS
    if labels[0] in PHRASES and args.signer!='S05':
        parser.error('Only S05 records held-out phrases')
    target = args.target if args.target is not None else (1 if labels[0] in PHRASES else 20)
    if target<1:
        parser.error('Target must be positive')
    detector = Detector()
    camera = cv2.VideoCapture(args.camera)
    try:
        if not camera.isOpened():
            raise SystemExit('Camera unavailable. Close the call or try --camera 1.')
        for label in labels:
            if not collect(camera,detector,args.signer,label,target):
                break
    finally:
        camera.release()
        detector.close()
        cv2.destroyAllWindows()
    progress()


if __name__=='__main__':
    main()
