r"""Extract keypoints from one video, the same way the reference clips were made. Needs MediaPipe.

    .venv-record\Scripts\python.exe -m training.extract_video "C:/path/clip.mp4" out.npy
"""
import sys
from pathlib import Path

import numpy as np

from training.import_videos import extract
from training.progressive_include import VideoDetector

if __name__ == '__main__':
    rows, _ = extract(Path(sys.argv[1]), VideoDetector)
    np.save(sys.argv[2], rows, allow_pickle=False)
