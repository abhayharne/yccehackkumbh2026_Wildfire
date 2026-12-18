# MAUNA Setu | Steps 8, 9 and 10

## What you can demonstrate today

Two laptops, one call. The doctor speaks or types. The patient sees large high-contrast captions, a screen flash, the doctor's sentence as an ordered list of signs, and a 3D demo or recorded skeleton playback. The patient's confirmed sentences reach the doctor with the signs and confidence behind them and are read aloud. Both screens show a live latency table with a pass or fail verdict against the 1.5 s and 1.2 s targets, and can export every sample as CSV.

**Evidence boundary.** The automated tests ran both browsers on one computer, so the latencies they print measure loopback, not a real network. The recogniser has no trained ISL model yet, so sign-to-doctor latency has been measured only with the recogniser bypassed. The built-in gestures are unverified approximations. The optional skeleton playback requires local recordings. Nothing here establishes accuracy or clinical reliability.

## Run it

Keep the full checkout. On the Windows GPU laptop, run these commands from the repository root with Python 3.12 x64 installed.

```powershell
Set-Location .\MAUNA-GPU
.\Start.cmd --call
```

1. Open the [doctor](http://127.0.0.1:5173/doctor?room=demo) and [patient](http://127.0.0.1:5173/patient?room=demo) pages on that laptop. Join both. Use headphones.
2. Under **Speak to the patient**, select **Local Whisper · Hindi / Hinglish** or **Local Whisper · English** and press **Start captions**. A short pause completes a phrase. Typing works independently.
3. Check the patient's caption bar and sign panel. Unknown or unsafe wording uses the full caption. Try **Preview signs** on the patient page before joining, then type “Do you have a headache?” on the doctor side after joining.
4. **Stop captions** keeps the call microphone active. Muting the call stops captioning. Unmute and start captions again to resume.

For two laptops or patient-side recognition, see the [GPU launcher guide](../MAUNA-GPU/README.txt). The combined launcher starts the call page and speech service only.

**Privacy.** Whisper processes the doctor's microphone locally. The call still sends normal audio, video and captions to the patient. Online browser speech may use a third-party service and requires explicit selection. Use fictional examples only.

## Step 8 | Patient and doctor screens

| Screen | What was added | Why |
| --- | --- | --- |
| Patient | Caption bar under the video. Yellow on black by default, white on black as an option. About 40 px by default. The bar expands so a long caption retains its first words. | A deaf patient must read the doctor without effort. |
| Patient | Size buttons (A−, A+) and a colour choice, remembered between visits. | Reading needs differ. |
| Patient | Screen-edge flash and a short vibration when the doctor starts a new utterance. At most one flash per 2.5 seconds. It fades once and never strobes. | A deaf patient cannot hear that the doctor started talking. |
| Patient | Recent captions list. | Catch up on a missed line. |
| Doctor | **Speak to the patient** panel with microphone captions, a typed fallback and a preview of the signs the patient will see. | Noisy rooms, no microphone, or unsupported browsers still work. |
| Doctor | Confirmed sentences list the signs and their confidence, for example `Signs: STOMACH 91% · PAIN 88%`. The sentence is also read aloud, with an option to turn that off. | The doctor sees what the model heard, not only the English. |
| Both | Latency table (Step 10). | Latency is a pass or fail gate. |

The doctor's microphone is ignored while a patient sentence is being read aloud, and for 0.8 seconds afterwards. Otherwise the speech synthesis would be heard by the speech recognition and sent back to the patient as if the doctor had said it.

## Step 9 | Doctor to patient

```
Doctor speaks ─▶ Whisper or Web Speech     ─▶ caption packet ──────────────▶ patient caption
                                  └▶ final transcript
                                       ─▶ English → gloss ─▶ signs packet ──▶ chips + avatar
```

Typed text takes the same path and is marked "(typed)" on the patient screen.

### English to ISL gloss (`web/src/gloss.js`)

The doctor-side dictionary contains 188 draft labels including the 45 labels in `data/clinical_signs.json`. The other 143 are text mappings for evaluation in `web/src/clinical-terms.js`. Adding an English mapping neither trains the recognition model nor provides a recorded movement.

| Doctor says | What the patient sees in the sign panel |
| --- | --- |
| Do you have a fever? | YOU FEVER with a yes/no question cue |
| When did you have a fever? | WHEN YOU FEVER with a question mark |
| How long have you been coughing? | HOW-LONG YOU COUGH with a question mark |
| Are you allergic to any medicine? | YOU MEDICINE ALLERGY with a yes/no question cue |
| I don't have any allergy | I ALLERGY NO |
| Take one tablet twice a day. | Full caption only |
| Do not take 0.5 mg after food. | Full caption only |

The caption always carries the original transcript within the 500-character message limit. The doctor sees a warning for longer speech results. Type up to 300 characters at once. If any sentence contains an unknown word, a detected dose or medication instruction, or exceeds the playback limits, the whole message uses captions only. The patient sees the full wording, earlier playback stops and replay is disabled until a new playable message arrives. The doctor sees the reason. If no single motion source covers the whole message, all its labels play as text.

These rules are experimental. They can miss qualifiers, scope and recognition errors. A fluent ISL reviewer still needs to check the vocabulary, word order and facial cues. Use fictional examples only. The grammar engine expects English text. Local Whisper translates Hindi and Hinglish before the grammar step.

### When playback starts

The doctor sends interim captions immediately. Sign playback waits for a final recognition result because a pause can come before a condition or correction. Typed submissions are final immediately. Waiting for final speech can increase playback latency.

### The avatar (`web/src/avatar.js`, `training/build_avatar_clips.py`)

Before joining, choose a phrase and click **Preview signs**. During a call, finalized packets drive the same player. The doctor can type a phrase under **Speak to the patient** or use speech input. Always check the full caption.

| Example | Demo sequence |
|---|---|
| Hello | HELLO |
| Do you have a headache? | HEAD → PAIN |
| Do you have a fever? | YOU → FEVER |
| Do you have chest pain? | Text only without a CHEST recording and a PAIN recording |

The patient browser loads Three.js 0.169.0 locally from `web/src/avatar/three.module.min.js` (MIT, see `THREE-LICENSE.txt`). The rig uses elbow inverse kinematics, wrist rotations, articulated fingers and a brow lift on yes/no questions. HEAD, PAIN and FEVER are hand-authored studies based on reference videos. HELLO and YOU are illustrative gestures. Fluent ISL review is pending. No videos or derived landmark sequences ship with this demo.

Playback chooses one source for the entire message. A complete local library match uses recorded 2D skeleton playback. Otherwise the player uses the 3D demo only if WebGL 2 is available and it covers every label. Remaining phrases show text. The player never animates a partial negation. Caption-only corrections cancel queued movements and clear replay.

Run `python -m training.build_avatar_clips` for optional recorded playback. The builder picks the most typical take for each sign, centres it on the shoulders, scales it to a fixed shoulder width and resamples it to 40 frames. Consecutive recordings blend over 160 ms.

- `web/src/avatar/clips.json` is git-ignored. It is derived from volunteers' landmark recordings and can reveal movement style. Share it only with their consent.
- Playback speed (Slow, Normal, Fast) and **Replay signs** are patient controls.
- A skeleton is less readable than a human signer. Whether this is understood by fluent ISL users has not been tested.

## Step 10 | Latency

### Clock synchronisation

The two laptops' clocks differ, so a time stamped on one is meaningless on the other. Each laptop pings the other over the reliable `ping` data channel, first six times quickly and then every four seconds, and keeps the best of its last eight samples (the one with the smallest round trip). With the sender's times t1 and t4 and the receiver's times t2 and t3:

```
round trip = (t4 − t1) − (t3 − t2)
offset     = ((t2 − t1) + (t3 − t4)) / 2        (remote clock minus local clock)
```

Worked example. The doctor's clock runs 5,000 ms ahead and each network leg takes 40 ms. t1 = 1000, t2 = 6040, t3 = 6041, t4 = 1081. Round trip = 81 − 1 = 80 ms. Offset = (5040 + 4960) / 2 = 5000 ms. A unit test recovers this offset. Until at least one sample exists, nothing is recorded.

The estimate assumes the two network legs take equal time. A one-way asymmetry of d milliseconds becomes an error of d / 2 in the offset.

### What each number means

| Measure | Starts | Stops | Target |
| --- | --- | --- | --- |
| Recognition | Both hands drop below the chest | The draft appears on the patient screen. Includes the 600 ms hands-down rule. | none |
| Patient review | First draft shown | Patient presses confirm. **Human time, excluded from the target.** | none |
| Patient confirm → doctor screen | Patient browser sends | Doctor screen is about to paint | none |
| **Sign → doctor text** | Hands drop | Doctor screen paints = recognition + transport | **< 1.5 s** |
| Sign → doctor voice | Hands drop | Speech synthesis starts | < 1.5 s |
| **Doctor speech → patient caption** | Local Whisper estimates the last voiced frame. Browser speech starts at transcript receipt. | Patient screen is about to paint | **< 1.2 s** |
| **Doctor speech → sign playback starts** | Same as captions for the final phrase | First motion frame submitted for immediate playback, excluding previews, replay and text | **< 1.2 s** |

The verdict needs at least five samples and uses the 95th percentile, so one lucky sample cannot pass. The table shows both directions on both screens. Each laptop measures what it receives and reports the value to the other over the `ping` channel.

**Honest boundaries.**

- The mandatory patient confirmation is a human step that the target did not account for. We report the machine time against 1.5 s and the review time separately, so judges can see both.
- Web Speech does not report when the doctor stopped speaking, only when text arrives. Browser speech samples therefore exclude recognition time. Local Whisper samples include the processing time after the most recent voiced frame, including the pause for a completed phrase. For a fully independent number, film both screens with a phone at slow motion.
- A sentence that has to wait behind a sign already playing is not counted for sign-playback latency, because the wait says nothing about processing.
- Practice examples never carry timing and are rejected by the protocol if they claim it. Forged or oversized packets are ignored.
- A browser pauses animation frames in a hidden tab, which would inflate every "painted" time. A hidden tab records nothing. Keep each laptop's page visible while measuring. We found this by opening both pages in one window: the first caption read 0.91 s on loopback instead of a few milliseconds.
- `performance.now()` is read just before the browser paints, so each number slightly underestimates the real on-screen time by up to one frame.

### CSV

**Download CSV** writes `time,source,metric,ms,note`. `source` is `local` when this laptop measured it and `reported` when the other laptop sent it. Use this file for the latency section of the evaluation report.

## Judge questions

**Why does the patient see the doctor's captions before the signs?** Local Whisper requests optional drafts about every 1.6 seconds when free. Playback waits for finalized wording to reduce the risk of signing an unfinished statement.

**How do you know the two clocks agree?** We measure the offset with NTP-style probes and show it on screen with the round trip. Latency is not recorded until the first sample arrives.

**Isn't confirmation too slow for 1.5 s?** The patient's confirmation is a deliberate safety step. We measure the machine time against the target and show the human time separately.

**What if the doctor says something with no sign?** An unknown word triggers a caption-only message. The doctor can rephrase it.

**Has a fluent signer checked the avatar?** No. The 3D gestures and draft grammar need review. Use fictional examples only.

**Does captioning work offline?** Local Whisper can work after package and model downloads. Online browser recognition may require internet.

**Can the doctor's speech synthesis be mistaken for the doctor's voice?** The app ignores microphone frames while speech synthesis plays and for 0.8 seconds afterwards. Use headphones to reduce echo.

## Verification

```powershell
Set-Location "C:\Users\SIDDHARTH\OneDrive\Desktop\HackKumbh\_push_tmp\mauna-setu"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
npm.cmd run test:unit          # motion, gloss rules, protocol checks, clock maths, statistics, CSV
npm.cmd run test:avatar        # two pages with simulated transport and speech, with and without WebGL
npm.cmd test                   # unit tests, then the two-browser call test (stop the demo first)
```

The browser test types a doctor message and checks captions, glosses, the caption-only fallback, the alert flash, size and colour controls, the clock and both latency verdicts. It sends confirmed sentences with timing over the real channel, and checks that practice, oversize and forged packets are ignored and that the CSV downloads. It does not use a microphone, a speech service or a recognition model.

## Files to show during technical review

- web/src/gloss.js turns English into glosses. tests/web_units.test.mjs checks it.
- web/src/protocol.js validates every structured packet and drops practice timing.
- web/src/latency.js has the clock, percentiles, verdicts and CSV.
- web/src/voice.js handles the doctor's speech, typed fallback and read-aloud.
- web/src/captions.js has the caption bar, controls and alert flash.
- web/src/avatar.js plays clips. training/build_avatar_clips.py builds them. tests/test_avatar_clips.py checks it.
- web/src/review.js and recognizer/safety.py carry the timing from the hands dropping to the doctor's screen.
