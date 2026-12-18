# MAUNA Setu | Steps 4 and 5

## What you can demonstrate today

Show how one sequence stays nearly unchanged when moved and scaled in the image. Then run the synthetic training test below to see a neural network learn four artificial motion patterns, export to ONNX and recognize their sequence through the same local WebSocket receiver as the call.

**Evidence boundary.** Synthetic waves demonstrate the software pipeline. They cannot establish Indian Sign Language accuracy, clinical reliability or live latency. At this checkpoint the project data folders contained zero real clips. The application declines synthetic checkpoints. There is no live ISL checkpoint in this repository.

The implementation follows the guide's Plan A. It segments motion and classifies individual signs. Continuous CTC training remains an optional experiment.

## Run from PowerShell

Use the mauna-setu directory. The current development laptop already has a working local virtual environment for these tests.

```powershell
Set-Location "C:\Users\SIDDHARTH\OneDrive\Desktop\HackKumbh\mauna-setu"
$env:OMP_NUM_THREADS = "1"
$env:MKL_NUM_THREADS = "1"
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_recognition.py -v
```

Expect tests for scale and position, missing hands, mirror symmetry, resampling, low-confidence rejection, continuous windows, signer separation, leakage prevention, training and WebSocket inference. The last test trains on temporary artificial data. Check that it runs rather than showing a skip. The temporary model is discarded.

On a fresh PC use Python 3.12 and install the recognition environment first.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-recognition.txt
```

The recording environment described in [ROUND_2.md](ROUND_2.md) stays separate. The full test suite also needs OpenCV. On a fresh PC install opencv-python into the test environment. To repeat the browser checks install Node, Chrome and the dependencies from package.json, then run npm.cmd test with the call server stopped. On a clean machine set the PYTHON environment variable to the virtual environment's Python executable for that test.

## Train on real examples

1. Record and review the 45 signs using the Step 3 recorder. Keep the same pseudonymous ID for each person. Review each sign with an ISL-fluent signer. In particular, make sure every prompt in the planned demonstration has matching examples in training and validation.
2. For clinical clips alone, run the first training command below. For combined training, extract the selected INCLUDE split and use the second command instead. It retains the source prefix on public labels to avoid silently merging words assumed to be translations. Check that both sources are present before reporting combined training.
3. The trainer checks for invalid clips, missing validation classes and exact duplicates crossing splits. It selects the best validation accuracy, breaking ties with lower validation cross-entropy. The exporter compares PaddlePaddle and ONNX Runtime outputs before replacing models/signs.onnx. Keep copies of any earlier models you want to retain.
4. Start the call after training. The application loads the ONNX file at startup. With no checkpoint, the call and landmark path remain available, and the patient sees that no model is loaded.

```powershell
.\.venv\Scripts\python.exe -m training.train --include none --epochs 20
```

Or use the combined dataset.

```powershell
.\.venv\Scripts\python.exe -m training.train --include include50 --epochs 20
```

Launch the patient app and receiver.

```powershell
.\.venv\Scripts\python.exe run.py
```

Open the [patient page](http://127.0.0.1:5173/patient?room=demo), join and start tracking. Try the reviewed sequence HEAD PAIN TWO DAY. Lower both hands for at least 600 milliseconds. Check for four separate glosses and model scores on the patient's screen. Check the doctor screen to confirm the draft stayed local. The receiver prints drafts in the patient terminal during a demo, so keep it private and use fictional examples. This test still needs real signers and a trained checkpoint.

## Step 4 | Normalization

**Why center on the shoulders?** A signer may move left in the image without changing the meaning of the sign. If L and R are shoulder locations, the midpoint is M = (L + R) / 2. Divide the point's displacement from M by the distance between shoulders.

| Case | Shoulder x positions | Wrist x | Normalized wrist x |
| --- | --- | --- | --- |
| Closer | 0.30 and 0.70 | 0.60 | (0.60 − 0.50) / 0.40 = 0.25 |
| Farther and shifted | 0.20 and 0.40 | 0.35 | (0.35 − 0.30) / 0.20 = 0.25 |

The example assumes level shoulders. Code uses both x and y for shoulder distance in normalized image coordinates. It masks frames with absent or nearly coincident shoulders. This approximation does not correct camera perspective, strong body rotation or different image aspect ratios. Keep framing consistent across devices. The z coordinates use group-specific reference points because the estimates do not share a calibrated physical origin.

**Why keep hand-relative features too?** Where the hand is matters for distinguishing the head from the chest. Finger positions relative to the wrist help describe the hand shape across locations. Both views are included.

**Why 754 features?**

| Group | Values per frame |
| --- | ---: |
| Visibility flags for left hand, right hand, pose, face | 4 |
| 83 body-relative landmarks × 3 | 249 |
| 42 wrist-relative landmarks × 3 | 126 |
| Changes in all 375 coordinates from the preceding frame | 375 |
| Total | 754 |

A saved example starts as T × 253. We linearly resample to 32 frames. Missing groups stay masked and a reappearing hand creates no false velocity spike. The differences describe movement per resampled step. They are not absolute speeds in metres per second.

The training set alone receives small random rotations, scaling, a timing change, dropped frames and optional left-right reflection. Mirroring also swaps left and right landmark indices. Verify that mirrored examples preserve the intended meaning before using directional vocabulary.

## Step 5 | Recognition

| Component | What it contributes |
| --- | --- |
| Linear projection | Summarizes each 754-value frame in 96 learned features. |
| Two temporal convolutions | Learn short motion patterns across five and three adjacent samples. |
| Bidirectional GRU | Reads each 32-frame buffer in both directions, using 128 hidden units per direction. |
| Attention | Assigns weights to the 32 hidden states and combines them into a 256-value summary. |
| Linear head and softmax | Produce one score per known label. Training uses cross-entropy on the logits. |

PaddlePaddle 3.1.1 was available locally. The training code uses that framework and the call uses ONNX Runtime. The computer's GPU was not needed for the synthetic test.

### Likely judge questions

**How do you find sign boundaries?** The segmenter estimates wrist and fingertip speed in shoulder widths per second. A rise starts a segment. A short dip can finish one. When movements flow together, 32-frame windows advance by eight frames and repeated winning labels suggest candidate boundaries. Lowering both hands below the estimated chest for 600 ms ends a phrase.

**How can a bidirectional GRU work live?** Both directions run over frames already buffered. The classifier can use later frames in that buffer. It cannot see the future beyond the newest frame. Buffering costs time.

**Can you claim half-second latency?** The current end-of-phrase rule alone waits 600 ms from the first hands-down frame. The guide's 500 ms target measured from that same point cannot be met with this rule. Measure detection delay and post-detection processing separately. Tune only on validation examples.

**What does a score of 90% mean?** The model assigns 0.90 of its softmax distribution to that label within its current vocabulary. This is not a calibrated 90% chance of correct medical interpretation. Below 0.55 we show UNKNOWN. That cutoff is provisional, and unknown signs can still score highly. Nothing is sent to the doctor as a confirmed translation.

**What could fail?** A held pose can lack enough starting motion. A low sign can look like rest. Quick signs can merge, repeated words can collapse, and poor framing can hide landmarks. Test these failures explicitly with real signers.

**How do you prevent leakage?** S01–S03 supply training data and S04 supplies validation. S05 and the continuous phrase folders are excluded from fitting and checkpoint selection. Public data keeps the official partitions. Benchmarks on unseen signers remain pending.

## Code map

- recognizer/normalize.py handles masking, resampling, feature construction and augmentation.
- recognizer/model.py implements the training graph.
- training/train.py selects data and trains the network.
- training/export_onnx.py writes the inference graph and validates the exported predictions.
- recognizer/segmenter.py identifies motion segments and classifies windows.
- recognizer/server.py handles incoming packets and returns patient-only drafts.
- tests/test_recognition.py contains all synthetic motion checks.
