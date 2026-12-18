# MAUNA Setu external training

## Results from 19 December 2026

These are offline research checkpoints. The live application still loads models/signs.onnx.

| Model | Training data | Development result |
| --- | --- | --- |
| models/csltr/gloss.pdparams | 611 continuous sequences, 90 sentence types, 163 glosses | 49 edits in 73 reference signs (67.1% gloss error), 0 of 20 exact sequences |
| models/isl500/hands.npz | 10 hand landmark clips, two signers, five labels | 9 of 10 correct in leave-one-signer-out validation before refitting |

The sequence model often guessed I YOU. The hand pilot confused ACCIDENT with PAIN once. Neither result establishes readiness for clinical use or the two-machine stage test. No held-out clinical test, signer-independent CSLTR score or latency measurement is claimed.

## Reproduce from the project root in PowerShell

The local training environment uses PaddlePaddle 3.1.1, NumPy and h5py 3.16.0. Frame extraction runs in the existing MediaPipe 0.10.21 recording environment. Keep training artifacts local.

~~~powershell
.\.venv-record\Scripts\python.exe -m training.csltr_frames "$HOME\Downloads\ISL_CSLRT_Corpus.zip" --workers 2
$env:OMP_NUM_THREADS = '1'
.\.venv\Scripts\python.exe -m training.train_csltr --epochs 30 --init data/include/progressive/rounds/05/signs.pdparams
.\.venv\Scripts\python.exe -m training.train_isl500
.\.venv\Scripts\python.exe -m training.check_external
~~~

The sequence recognizer starts from the local INCLUDE round 05 backbone. It learns ordered glosses using CTC without manual time boundaries. The selected checkpoint is epoch 10. The last epoch is saved separately. The frame release contains 18,863 JPEGs grouped into 663 sequences. Two clips failed quality checks and two duplicate copies were skipped. Four sentence types (28 sequences) remain reserved. Three sentence types (20 sequences) were used for validation. Numeric sequence folders are not confirmed signer IDs. See models/csltr/validation.json for each prediction.

## Expand the ISL500 pilot

Run one command in a network-connected shell. The bulk download was blocked by DNS in the training environment, so only the individually downloaded pilot files have been verified. This will refit the separate hand model after the downloads finish. Existing downloaded clips are reused.

~~~powershell
.\.venv\Scripts\python.exe -m training.train_isl500 --fetch all
~~~

Use --fetch clinical for a smaller selection of exact label matches. The downloader targets MediaPipe HDF5 files and skips video. For the full cohort, users 1–11 train, 12–13 validate and 14–15 remain reserved. The pilot used only users 001 and 002, with one clip each of ABSENT, ACCEPT, ACCIDENT, HEAD and PAIN. The downloaded arrays have shape (frames, 2, 21, 3). The hand classifier uses pooled wrist trajectories and palm-normalized finger coordinates. No shoulders or face coordinates are inferred.

## Sources

- Elakkiya R and Natarajan B (2021), [ISL-CSLTR v1](https://doi.org/10.17632/kcmpdxky7p.1), CC BY 4.0. Derived data consists of extracted MediaPipe landmarks and normalized gloss labels.
- [ISL500 / ISL-DATA](https://huggingface.co/datasets/ISL500/ISL-DATA), research and academic use. Pilot file provenance is recorded in training/train_isl500.py.
