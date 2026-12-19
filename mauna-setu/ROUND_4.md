# MAUNA Setu | Steps 6 and 7

## Run the demonstration

Use PowerShell. Stop any older MAUNA server on ports 5173 and 8000 first.

```powershell
Set-Location "C:\Users\SIDDHARTH\OneDrive\Desktop\HackKumbh\mauna-setu"
python run.py --practice
```

Open [Patient practice](http://127.0.0.1:5173/patient?room=demo&practice=1) and [Doctor](http://127.0.0.1:5173/doctor?room=demo) in separate Chrome windows. Join both sides, allow camera and microphone for the call, and mute the microphones to avoid feedback. Scroll below the patient video.

Practice mode accepts a small set of fictional inputs over a local WebSocket. It skips model downloads, requires no recordings and labels shared examples on both screens. The call itself is real. If you cannot open the camera twice, try the terminal-only examples with `python -m recognizer.practice`.

### A one-minute explanation for judges

1. Select **Medicine allergy + head shake** and press **Review example**. Read the negative sentence out loud. Show that nothing appears in doctor chat. Discard the draft.
2. Choose **Uncertain sign**. The top sign has a sample score of 42%. The send button is disabled. Select **STOMACH**, inspect the new sentence and send the practice example. Show the doctor’s message and location marker.
3. Select **Two times or two nights?**. The same glosses can carry two meanings. Show both choices and explain that only the patient can resolve this ambiguity. Picking a meaning still requires confirmation.
4. State the evidence honestly. The sample inputs demonstrate the review workflow. The camera-based classifier still needs reviewed ISL recordings, training and testing with unfamiliar signers.

## Step 6 | Facial and body cues

A **gloss** is a short label for a sign, such as PAIN. A **non-manual cue** is a movement outside the hands, such as head motion. We treat these cues as possible evidence about the intended message.

| Cue | Detection rule | How it is used |
| --- | --- | --- |
| Head shake | At least three sufficiently large horizontal direction reversals in 1.5 seconds. Horizontal range must dominate vertical range. | Suggest NEG for a supported phrase. |
| Nod | At least two dominant vertical direction reversals. | Can approve an eligible greeting only during a six-second gesture window the patient deliberately opens. |
| Raised eyebrows | Three seconds of neutral observations, then an increase greater than 15% in the normalized eye-to-brow gap for 200 ms. | Suggest a question for a supported pattern. |
| Pointing | The index fingertip stays near a landmark-based region for 250 ms. | Suggest a location only when PAIN is present. |
| Thumbs-up | Thumb above the other fingers with curled fingers for 450 ms. | Same limited approval window as a nod. |

These thresholds are engineering starting points. They are not validated linguistic rules. Camera vibration, signing style, partial visibility and head movements unrelated to language can produce errors.

**Why shoulder-relative movement?** For each point, first adjust horizontal coordinates for image aspect ratio. Subtract the midpoint of the shoulders and divide by their separation. A person sliding sideways with stationary head posture should produce much less relative nose movement. A minimum excursion rejects small jitter.

**How is the eyebrow test calculated?** Divide the vertical eye-to-brow gap by the brow-to-chin distance. The baseline is the median of at least 12 valid samples spanning three seconds. If the baseline is 0.20, the trigger is above 0.23. Hold a neutral expression for calibration. Restart tracking to recalibrate.

**Does proximity prove touch?** No. A single 2D camera can confuse a hovering hand with contact. Chest and stomach are estimated between shoulders and hips. This layout cannot reliably locate a touch on the back or leg. Use explicit signs for these. When an explicit sign and a suggested region conflict, the patient is asked to retry. The location graphic does not indicate body side or medical severity.

## Step 7 | Building and checking a sentence

The rules consume full sequences. Unsupported combinations are held back. Examples include the following.

| Input | Local result |
| --- | --- |
| HEAD PAIN TWO DAY | I have had a headache for two days. |
| MEDICINE ALLERGY | I have a medicine allergy. |
| MEDICINE ALLERGY + NEG | I have no medicine allergies. |
| YOU MEDICINE GIVE + QUESTION | Will you give medicine? |
| PAIN + sustained stomach pointing | I have stomach pain. |
| VOMIT NIGHT TWO | Ask whether the patient meant twice at night or on two nights. |

The question template places the verb before the object in English. The project supports a small set of reviewed patterns. Broader ISL grammar, regional variation and negation scope require validation with fluent signers.

### Why take the minimum?

Suppose three sign scores are 0.98, 0.97 and 0.46. Their mean is about 0.803. That hides the weak sign. The minimum is 0.46, so the patient sees a correction request. This is a conservative decision rule, not a calibrated probability of correctness.

| Lowest score | Behavior |
| --- | --- |
| Below 0.55 | Block sending. Re-sign or explicitly resolve each uncertain word using available alternatives. |
| 0.55 to below 0.80 | Ask for confirmation. Offer up to three candidates for uncertain words. |
| At least 0.80 | Clinical sentences and negation still require explicit confirmation. Only HELLO and THANK-YOU qualify for optional automatic sharing. It is off by default. |

Candidates come from the classifier's highest scores. The sample menu uses clearly marked fictional scores. A correction does not increase a model score. Each correction creates a fresh draft ID. An approval referring to an older ID is ignored. The local receiver returns its own reviewed sentence rather than trusting replacement text supplied by a browser command. Discard, stop tracking and peer departure clear the review.

**Can an LLM add a symptom?** There is no LLM provider connected. English comes from deterministic templates. The optional rewrite guard accepts only exact, previously approved sentence pairs, and rejects a late or altered suggestion. A test rejects an added fever, changed negation, invented duration and extra medication. This limited guard cannot prove that the initial recognition is correct.

**What does the doctor receive?** Unconfirmed generated text remains local. After approval the reliable WebRTC channel carries the reviewed sentence and optional location. In ordinary call mode, camera, audio, typed chat and shared landmarks have their own controls. A patient confirmation label describes the prototype workflow. It does not authenticate a person's identity.

## Verification

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_review.py -v
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
npm.cmd test
```

Stop the demo before browser tests. The browser test launches two Chrome sessions with synthetic media. It checks correction, cancellation, draft privacy, a single approved message, a pain marker, ambiguous timing and cleanup on disconnect. Python tests exercise synthetic landmarks, a test classifier, and the real local WebSocket protocol.

A 5,000-call local microbenchmark of the HEAD PAIN TWO DAY template measured a median 6.5 microseconds and p95 of 7.7 microseconds on the development machine. This measures sentence construction alone. It excludes camera capture, inference, phrase completion, the human decision and network transport.

Live use requires the model assets and real checkpoint described in [ROUND_2.md](ROUND_2.md) and [ROUND_3.md](ROUND_3.md). Use fictional examples only. No clinical deployment claims are supported by these tests.

## Files to show during technical review

- recognizer/nonmanual.py computes the gesture and location evidence.
- recognizer/grammar.py implements the sentence patterns and alternative interpretations.
- recognizer/safety.py owns the draft and the confidence-based decisions.
- recognizer/llm_polish.py contains the optional rewrite guard.
- recognizer/server.py joins the recognizer and the local review protocol.
- web/src/review.js displays choices and gates delivery to WebRTC.
- tests/test_review.py contains the gesture, grammar and safety checks.
