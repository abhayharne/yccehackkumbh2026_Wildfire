# INCLUDE dataset preparation

The full AI4Bharat INCLUDE release has 44 video ZIP archives (56.8 GB). We use the official 4,292 clip paths, preserving the train (3,127), validation (348) and test (817) partitions.

Source and attribution: [AI4Bharat INCLUDE](https://github.com/AI4Bharat/INCLUDE/tree/master/train_test_paths), [Zenodo release](https://zenodo.org/records/4010759), CC BY 4.0. A. Sridhar, R. G. Ganesan, P. Kumar and M. Khapra, *INCLUDE: A Large Scale Dataset for Indian Sign Language Recognition*, ACM Multimedia 2020, DOI 10.1145/3394171.3413528.

From the MAUNA Setu directory in PowerShell:

```powershell
python data/include/download.py --check
python data/include/download.py
```

The downloader saves archives in Downloads/MAUNA-INCLUDE by default, verifies each ZIP against its published MD5, and resumes partial transfers when the command is rerun. It pauses if space is insufficient. Use an external disk via `--folder` for additional storage. Do not unpack all archives on a nearly full drive; process them in batches.

The isolated-sign trainer now saves a Paddle checkpoint alongside the ONNX model and accepts `--init-from` and `--lr` for fine-tuning on real clinical-sign recordings. The full INCLUDE manifest has 263 training labels and 247 validation labels, so its missing validation coverage still needs explicit handling before full-dataset training. Keep the official test split untouched.

Status: acquisition in progress. No real clinical recognition accuracy or completed training is claimed in this update. No videos, personal recordings, model weights or downloaded binary assets are committed.
