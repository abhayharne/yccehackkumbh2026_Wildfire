# MAUNA Setu — A Two-Way Bridge Between Deaf Patients and Doctors

**HackKumbh · Problem MED-04 · Indian Sign Language (ISL) ⇄ Spoken Language in clinical consultations**

MAUNA Setu ("Silent Bridge") is a browser-based video-consultation prototype. A deaf patient signs, a doctor speaks, and each side receives the other in a form they can use, in real time and with a human confirmation step before anything reaches the doctor.

---

## Table of contents
1. [What it does](#what-it-does)
2. [Architecture](#architecture)
3. [Feature list](#feature-list)
4. [ML / DL pipeline](#ml--dl-pipeline)
5. [Safety design](#safety-design)
6. [Repository layout](#repository-layout)
7. [Quick start](#quick-start)
8. [Training and evaluation](#training-and-evaluation)
9. [Testing](#testing)
10. [Current status and honest limits](#current-status-and-honest-limits)
11. [Roadmap (not yet built)](#roadmap-not-yet-built)
12. [Documentation index](#documentation-index)

---

## What it does

| Direction | Flow |
| --- | --- |
| **Doctor → Patient** | Doctor speaks or types → local Whisper speech-to-text → large high-contrast captions + screen flash + ordered sign list + 3D avatar / skeleton playback |
| **Patient → Doctor** | Webcam → MediaPipe landmarks → motion segmentation → sign classifier → ISL grammar to English sentence → **patient confirms** → doctor reads it and hears it spoken, with the signs and confidence behind it |

Both sides join a peer-to-peer WebRTC call (video, audio, chat) with a live latency table.

## Architecture

```
 Patient laptop                                         Doctor laptop
 ┌──────────────────────────┐   WebRTC (A/V + data)   ┌─────────────────────────┐
 │ Camera → MediaPipe       │◄───────────────────────►│ Mic → Whisper (local)   │
 │ Segmenter → CNN+BiGRU    │                         │ Captions / typed input  │
 │ Grammar → Review/Confirm │        Signaling        │ Confirmed sentence view │
 │ Caption bar + 3D avatar  │◄──── (WebSocket) ──────►│ Latency table + CSV     │
 └──────────────────────────┘      signaling/server   └─────────────────────────┘
```

- `signaling/server.py` — room-based WebSocket signaling, LAN mode, serves the web client.
- `recognizer/server.py` — patient-side recognition service.
- `MAUNA-GPU/` — Windows launcher with a local GPU Whisper speech service (Hindi/Hinglish and English).

## Feature list

**Call**
- Patient and doctor roles, room links, device preview, mute, stop video, leave, text chat.
- Runs on one laptop or two laptops over a trusted LAN or hotspot.

**Doctor → Patient accessibility**
- Caption bar with yellow-on-black or white-on-black, adjustable size, remembered between visits; long captions keep their first words.
- Rate-limited screen-edge flash and short vibration when the doctor starts a new utterance (never strobes).
- Recent-captions history.
- Local Whisper captions (Hindi/Hinglish translation or English), with a typed fallback.
- Echo guard: the doctor's microphone is ignored while a patient sentence is read aloud.
- Phrase to sign-gloss mapping, played on a hand-authored 3D avatar (Three.js, WebGL 2) or recorded skeleton clips.

**Patient → Doctor recognition**
- MediaPipe holistic landmarker (hands, pose, face) shared between browser and training.
- Motion segmentation that splits continuous signing into individual signs.
- Sign classifier (CNN + bidirectional GRU + attention) exported to ONNX.
- Non-manual cue detection (eyebrow raise for questions) with per-signer neutral calibration.
- ISL gloss-order to English template grammar.
- Top-3 alternatives the patient can pick if the first guess is wrong.
- Local rewrite guard that only allows reviewed sentence rewrites and rejects any added symptom, number or medicine.

**Tooling**
- Data pipeline: clinical-sign recording tool, INCLUDE dataset import, keypoint extraction, landmark normalisation, stitched-phrase generator, avatar-clip builder.
- Training, ONNX export, and a full evaluation report generator (`EVAL_REPORT.md`).
- Pre-flight checker for stage readiness, random drill-phrase generator, stage runbook.
- Live latency table with pass/fail against 1.5 s (sign→doctor) and 1.2 s (doctor→patient) targets and CSV export.

## ML / DL pipeline

| Stage | Module | Technique |
| --- | --- | --- |
| Landmark tracking | `training/landmarks.py`, `setup_tracking.py` | MediaPipe hands + pose + face |
| Normalisation | `recognizer/normalize.py` | Shoulder-centred, scale-normalised, wrist-relative fingers, velocity features |
| Segmentation | `recognizer/segmenter.py` | Motion-energy based sign boundary detection |
| Classification | `recognizer/model.py`, `training/train.py` | 1D CNN → bidirectional GRU → attention → softmax (PaddlePaddle), with augmentation |
| Pretrained option | `recognizer/openhands.py`, `setup_openhands.py` | Patient-local pretrained INCLUDE ST-GCN (ONNX) single-sign mode, run with `python run.py --openhands` |
| Non-manual cues | `recognizer/nonmanual.py` | Eyebrow-raise detection against calibrated neutral face |
| Grammar | `recognizer/grammar.py` | ISL gloss order to English sentence templates |
| Rewrite guard | `recognizer/llm_polish.py` | Local, allowlist-only sentence rewrites; no external provider, no new claims |
| Safety | `recognizer/safety.py` | Confidence gating, review-before-send |
| Deployment | `training/export_onnx.py` | ONNX Runtime inference |
| Evaluation | `training/evaluate.py` | Wilson 95% intervals, gloss error rate, normalisation ablation across seeds, held-out signer |

## Safety design

- **Nothing reaches the doctor without patient confirmation.** Stale approvals are rejected.
- Low-confidence recognitions are never auto-offered as a sentence; the patient gets the Top-3 choices.
- Ambiguous gloss sets produce choices, not a guessed sentence.
- Rewrites outside the reviewed allowlist, or that add a symptom, number or medicine, are discarded.
- Medication instructions from the doctor fall back to full captions, not signs.
- The evaluation report verifies the test signer was never used for fitting and refuses synthetic models.
- Privacy: speech runs locally; use fictional data only. The prototype has no authentication or TLS for LAN signaling.

## Repository layout

```
mauna-setu/
├─ signaling/        WebSocket signaling + static server
├─ web/              Patient/doctor client (WebRTC, captions, avatar, latency)
├─ recognizer/       Segmenter, model, grammar, safety, non-manual, LLM guard
├─ training/         Data prep, training, ONNX export, evaluation, drill, stitching
├─ data/             Phrase list, clinical sign list, INCLUDE splits and downloader
├─ eval/             Evaluation outputs and latency CSVs
├─ tests/            Python + Node + browser tests
├─ MAUNA-GPU/        Windows GPU launcher and local Whisper service
├─ preflight.py      Stage-readiness checker
├─ run.py            Main launcher
└─ *.md              Round guides, runbook, evaluation report
```

## Quick start

Requirements: Python 3.10+ (3.12 x64 for the GPU launcher), Chrome or Edge.

```powershell
python -m pip install -r requirements.txt
python signaling/server.py
```

Open the [patient](http://127.0.0.1:5173/patient?room=demo) and [doctor](http://127.0.0.1:5173/doctor?room=demo) pages, press **Join call** in both, use headphones.

**Two laptops** on a trusted network:
```powershell
python signaling/server.py --lan                       # laptop A
python signaling/server.py --connect <A-IP>:5173       # laptop B
```

**Local Whisper captions (Windows + NVIDIA GPU):**
```powershell
Set-Location .\MAUNA-GPU
.\Start.cmd --call
```

**Pre-flight before a demo:** `python preflight.py --role patient` / `--role doctor`.

## Training and evaluation

```powershell
python -m pip install -r requirements-ml.txt
python -m training.train --include include50 --epochs 20   # writes models/signs.onnx
python -m training.evaluate --all --seeds 0 1 2            # writes EVAL_REPORT.md
python -m training.drill --n 10                            # unseen rehearsal phrases
```

Data collection: see `ISL-recording-checklist.md` and `INCLUDE_DOWNLOAD.md`.

## Testing

```powershell
python -m pytest tests
npm install
npm test                      # two-browser call test
node --test tests
```

Tests cover capture, recognition, review/safety rules, ONNX loading, avatar clips, preflight, evaluation, and an end-to-end two-browser call.

## Current status and honest limits

- The call, captions, sign display, review/confirm flow, latency measurement, training, evaluation and tooling are implemented and tested.
- **No trained ISL model or recorded ISL dataset is committed.** `EVAL_REPORT.md` therefore reports no accuracy or latency numbers. Recognition accuracy has not been established.
- Pipeline tests use synthetic motion patterns, which prove the code works, not that ISL is recognised.
- The 3D avatar's gestures are hand-authored approximations and need review by a fluent ISL signer.
- Automated latency tests ran on loopback, not a real network.
- Not a medical device. Do not use for real clinical decisions.

## Roadmap (not yet built)

These are planned ideas, not features of the current build:

- CTC / transformer-based continuous sign recognition trained on stitched and real continuous phrases (Plan B in `ROUND_6.md`).
- Sign-language translation with a pretrained vision-language model, replacing template grammar.
- Self-supervised pretraining on unlabelled signing video; multi-signer and domain adaptation.
- Learned neural avatar / pose-to-video synthesis instead of hand-authored gestures.
- Federated, on-device fine-tuning per signer.
- Uncertainty calibration (temperature scaling, conformal prediction) for the confidence gate.
- Regional sign variants and more clinical vocabulary; clinician and Deaf-community review studies.

## Documentation index

[ROUND_2](mauna-setu/ROUND_2.md) capture and data · [ROUND_3](mauna-setu/ROUND_3.md) recognition · [ROUND_4](mauna-setu/ROUND_4.md) cues and review · [ROUND_5](mauna-setu/ROUND_5.md) screens and latency · [ROUND_6](mauna-setu/ROUND_6.md) evaluation and stage readiness · [STAGE_RUNBOOK](mauna-setu/STAGE_RUNBOOK.md) · [EVAL_REPORT](mauna-setu/EVAL_REPORT.md) · [GPU launcher](MAUNA-GPU/README.txt)
