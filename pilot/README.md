# MAUNA Setu five-label pilot

The pilot uses the SignNet architecture from commit 1df8017. Keep this checkpoint separate from the application default during testing. It is an experimental closed-set model. It may give high scores to unrelated movements. COLD_UNVERIFIED is a literal visual label with uncertain meaning. It must not be interpreted as a diagnosis or symptom.

## Outcomes

The exported model reproduced 6 of 6 training labels on trimmed landmark sequences. On full-length replay using the project's Segmenter, four clips yielded exactly one correct sign. Fever repeated twice. The second pain file ended with PAIN pending after 480 ms of rest, before the required 600 ms.

The two separate holdout runs each excluded an entire pain file before training. Both mistaken predictions were FEVER, for 0 of 2 correct on withheld pain clips. No other label had a second source clip. No new-signer accuracy was measured. See results.json for individual results.

## Reproduce

Copy this pilot directory to a scratch location before retraining to preserve the published model. Put the six source files in its videos folder preserving the original names listed in results.json. The bundle excludes source videos. Use a fresh directory for new inputs as extract.py reuses existing landmark arrays. From mauna-setu, set PYTHONPATH to the working directory and use the recording environment with the project's holistic_landmarker.task available under web/vendor. Run extract.py, then recover_head.py. Use the recognition environment with PaddlePaddle 3.1.1 and ONNX Runtime for train_pilot.py. The commands below assume Bash. Set PILOT to the absolute path of the scratch copy.

~~~sh
export PYTHONPATH="$PWD"
.venv-record/bin/python "$PILOT"/extract.py
.venv-record/bin/python "$PILOT"/recover_head.py
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python "$PILOT"/train_pilot.py
~~~

Source frames were 256 by 144 at 25 fps. Extraction uses a central square crop, neutral padding for the head clip and a MediaPipe 0.10.21 workaround for missing packets. A second pass uses hand detection near the right wrist for HEAD. Training trims outer frames without visible hands, applies the repository's normalization and augmentation, and uses 40 fixed epochs with seed 42 and balanced batches. This pilot uses a separate training loop because the standard trainer requires independent validation for every label. The repository exporter checks Paddle and ONNX output agreement. The final signs.onnx uses all six sources. No clinical validation set was used.
