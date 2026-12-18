"""Extract INCLUDE clips without random repartitioning or cross-clip detector state."""
import argparse
from pathlib import Path

import cv2
import numpy as np

from include_data import BASE, manifests
from landmarks import Detector, save, validate


def extract(video, target, factory=Detector):
    if target.exists():
        validate(np.load(target,allow_pickle=False))
        return 'existing'
    if not video.is_file():
        raise FileNotFoundError(video)
    capture = cv2.VideoCapture(str(video))
    detector = None
    try:
        fps = capture.get(cv2.CAP_PROP_FPS)
        if not capture.isOpened() or not np.isfinite(fps) or fps<=0:
            raise ValueError('Cannot decode video or read its frame rate')
        detector = factory()
        rows = []
        while True:
            ok, bgr = capture.read()
            if not ok:
                break
            rows.append(detector(bgr,len(rows)*1000/fps))
        expected = capture.get(cv2.CAP_PROP_FRAME_COUNT)
        if expected>0 and len(rows)<expected*0.95:
            raise ValueError('Truncated clip')
        save(target,rows)
        return 'saved'
    finally:
        capture.release()
        if detector:
            detector.close()


def main():
    cli=argparse.ArgumentParser()
    cli.add_argument('--dataset',choices=['include50','include'],default='include50')
    cli.add_argument('--videos',type=Path,default=BASE/'raw')
    cli.add_argument('--limit',type=int)
    args=cli.parse_args()
    if args.limit is not None and args.limit<1:
        cli.error('Limit must be positive')
    entries = list(manifests(args.dataset).items())[:args.limit]
    failed = 0
    for clip,split in entries:
        target = BASE/'keypoints'/args.dataset/split/(str(clip)+'.npy')
        try:
            print(extract(args.videos/clip,target),split,clip)
        except (ValueError,OSError,RuntimeError,cv2.error) as err:
            failed+=1
            print('REVIEW',clip,err)
    print(len(entries)-failed,'usable clips of',len(entries))
    if failed:
        raise SystemExit('Incomplete extraction. Review failed clips before evaluation.')


if __name__=='__main__':
    main()
