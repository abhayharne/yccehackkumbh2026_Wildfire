# EVAL_REPORT

Generated 2026-12-18 07:53 UTC from commit `a5e2e44` by `python -m training.evaluate`. Every figure below was computed from the files named here. A section that could not be computed says why instead of showing a number.

## 1. Setup

| Item | Value |
| --- | --- |
| Clinical isolated clips per signer | none |
| INCLUDE clips (train / val / test) | 0 / 0 / 0 |
| Continuous phrase takes per signer | none |
| Split | train S01, S02, S03 / validation S04 / **test S05 (never used for fitting or tuning)** |
| Model | not evaluated. No model at models/signs.onnx. Train one with python -m training.train. |

## 2. Isolated sign accuracy

**Held-out signer S05, clinical vocabulary:** not evaluated. No model at models/signs.onnx. Train one with python -m training.train.

**Official INCLUDE-50 test split:** not evaluated. No model at models/signs.onnx. Train one with python -m training.train.

## 3. Continuous recognition

Each take goes through the same segmenter, cue detector and review rules as the live call, followed by 0.9 s of resting hands. Gloss error rate is the edit distance to the reference glosses divided by the number of reference glosses.

**Genuine continuous phrases (S05):** not evaluated. No model at models/signs.onnx. Train one with python -m training.train.

**Stitched phrases (S05 isolated clips + interpolated transitions):** not evaluated. No model at models/signs.onnx. Train one with python -m training.train.

## 4. Normalisation ablation

Not evaluated. Needs clips in the train, validation and test splits.

## 5. Latency

Not evaluated. No CSV files in eval/latency. On each laptop press Download CSV on the latency table after a rehearsal and save both files there.

## 6. Safety

Not evaluated. No continuous takes were scored.

Rules covered by unit tests rather than by this report: minimum-confidence gating, Top-3 correction, stale-approval rejection, and rejection of language-model text that adds a symptom, a number or a medicine (tests/test_review.py).

## 7. Limitations

- Scores come from a model trained on a small, student-recorded vocabulary. They do not establish clinical reliability.
- ISL gloss orders and the sentence templates have not been reviewed by fluent signers.
- One held-out signer gives a wide interval. Report the intervals, not just the percentages.
- Plan B (a CTC model trained on stitched phrases) was not built. Continuous recognition uses motion segmentation followed by isolated classification.
- No confusion-matrix image is produced. The confusion lists are in eval/*.csv.

## 8. Reproduce

```powershell
python -m training.train --include include50 --epochs 20
python -m training.evaluate --all --seeds 0 1 2
```
