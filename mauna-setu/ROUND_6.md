# MAUNA Setu | Steps 11 and 12

## What you can demonstrate today

One command, `python -m training.evaluate --all`, rebuilds `EVAL_REPORT.md` from whatever recordings, model and latency files exist, and says plainly which sections it could not compute. `python preflight.py --role patient` (or `doctor`) checks a laptop before the demo. `python -m training.drill` draws random 3 to 5 sign phrases for rehearsal. [STAGE_RUNBOOK.md](STAGE_RUNBOOK.md) is the script, checklist and failure playbook for the stage slot.

**Evidence boundary.** The repository still has no real ISL recordings and no trained model, so the committed `EVAL_REPORT.md` contains no accuracy, error-rate or latency figures. Every section says "not evaluated" and why. The pipeline itself is tested with artificial motion patterns, whose results are bannered as synthetic. Nothing here says how well the system recognises Indian Sign Language.

## Step 11 | Evaluation

```powershell
Set-Location "C:\Users\SIDDHARTH\OneDrive\Desktop\HackKumbh\_push_tmp\mauna-setu"
python -m training.train --include include50 --epochs 20        # writes models/signs.onnx
python -m training.evaluate --all --seeds 0 1 2                 # writes EVAL_REPORT.md and eval/
```

Without `--all` the slow ablation is skipped. `--include none` evaluates clinical signs only.

### What the report contains

| Section | Source | How it is computed |
| --- | --- | --- |
| Isolated Top-1 and Top-3, held-out signer | data/clinical/S05 | The ONNX model ranks each clip. Top-3 is correct when the true sign is among the three best. A 95% Wilson interval is shown beside every percentage. |
| Isolated Top-1 and Top-3, INCLUDE-50 | data/include/keypoints/include50/test | The official test partition. |
| Genuine continuous phrases | data/phrases/S05, the 15 prompts in data/phrases15.json | Each take runs through the live segmenter, cue detector and review rules. Gloss error rate = (substitutions + deletions + insertions) / reference glosses. |
| Stitched phrases | S05 isolated clips joined with interpolated transitions (training/stitch.py) | A fallback until real continuous takes exist. Reported separately and labelled optimistic. |
| Normalisation ablation | Five variants trained from scratch | Raw coordinates, shoulder-centred, plus wrist-relative fingers, plus velocity, plus augmentation. Several seeds give a range, so noise can be told from a real difference. |
| Latency | eval/latency/*.csv | The CSV from each laptop's latency table. Only samples that laptop measured itself are counted. |
| Safety | The continuous takes | How many wrong sentences were offered for confirmation, and how many reached the doctor with no confirmation (the target is zero). |

### Why you can trust the numbers

- **The test signer is checked, not assumed.** The trainer stores the signer split in the model file. The report compares it with the test signer and prints `FAILED` if S05 was used for training or validation. A model with no split record is reported as unverifiable.
- **A synthetic test model is refused.** Without `--allow-synthetic`, the report says so instead of showing numbers.
- **Missing signs count as errors.** A held-out clip whose label the model has no class for is wrong, and listed.
- **Unusable clips are named.** They are left out and listed in the report rather than silently dropped.
- **Ambiguous prompts are scored fairly.** `VOMIT NIGHT TWO` correctly produces no sentence, only two choices for the patient. It counts as right when the right two choices are offered.
- **The eyebrow cue needs calibration.** Question detection learns the signer's neutral face over three seconds. It is evaluated only if `data/phrases/S05/NEUTRAL/` holds a neutral clip. Otherwise the report says it was not evaluated.

### The ablation, in plain words

The same network is trained five times, each time with one more ingredient, then tested on the signer it never saw. If each ingredient helps, accuracy rises down the table. If a difference is smaller than the spread across seeds, it is noise and should not be claimed. In the artificial-pattern test the raw-coordinate variant scored far lower than the shoulder-centred one, which shows the pipeline can tell variants apart. That is not evidence about ISL.

### What was not built

**Plan B (a CTC model trained on stitched phrases) was not built.** It would need real recordings to train on, a new ONNX exporter for the live call, and a separate comparison, and none of that can be checked without data. Continuous recognition uses motion segmentation followed by isolated classification, and the report says so.

## Step 12 | Stage readiness

| Tool | Use |
| --- | --- |
| `python preflight.py --role patient` | Checks Python packages, MediaPipe files, a non-synthetic trained model that covers the 15 phrases, avatar clips, free ports, Chrome, the laptop's network address and the command for the other laptop. |
| `python preflight.py --role doctor` | Chrome, internet for speech captions, and the free port. |
| `python -m training.drill --n 10` | Random 3 to 5 sign phrases that are never one of the 15 test prompts. Rehearse with these, because the live test uses input the system has not seen. |
| [STAGE_RUNBOOK.md](STAGE_RUNBOOK.md) | Timeline, equipment, the four-minute script, failure playbook, rehearsal log and claims you may and may not make. |

Preflight never opens the camera or microphone. Check those by eye. It exits with code 1 if anything fails, so it can be run before each rehearsal.

## Judge questions

**Is your accuracy signer-independent?** Yes by design: one signer is held out entirely, and the report verifies from the model file that the signer was not used for training or validation. With one held-out signer the interval is wide, and we print it.

**Where does the continuous error rate come from?** From the same segmenter and review rules the live call uses, run over the 15 prompts recorded without pauses by the held-out signer. We also report a stitched benchmark, but label it optimistic.

**Why is there no CTC model?** It cannot be validated without real recordings, and the live call would need a new exporter. We chose to measure the simpler method honestly.

**Can a wrong sentence reach the doctor?** Every clinical sentence needs the patient's explicit confirmation. The report counts wrong sentences offered for confirmation and wrong sentences sent with no confirmation. The second must be zero, and the first still depends on the patient noticing.

**What do your latency numbers include?** See ROUND_5.md. Machine time excludes the patient's review time, which is listed separately.

## Verification

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
npm.cmd test
```

The new tests cover edit distance, intervals, scoring with unknown labels, wrong-sentence flags, latency aggregation, stitching, a full evaluation run on artificial patterns (including the refusal of a synthetic model, a leaky-split detection and a five-variant ablation), every preflight check and the drill.

## Files to show during technical review

- training/evaluate.py computes every number in EVAL_REPORT.md.
- training/stitch.py builds the fallback continuous benchmark.
- training/train.py now separates `fit` from export so the ablation reuses the training loop, and stores the signer split in the model.
- recognizer/normalize.py gained a switch for raw coordinates, used only by the ablation.
- preflight.py and training/drill.py prepare the stage.
- tests/test_evaluate.py and tests/test_preflight.py check them.
