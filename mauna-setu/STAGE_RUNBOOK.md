# MAUNA Setu | Stage runbook

This is for the live slot. It assumes the system as it exists in this repository. Fill the blanks from your real rehearsals. Never write a number here that you did not measure.

## 0. The pass or fail gate (from the brief)

- A live two-machine WebRTC call. Not pre-recorded, not one machine.
- Continuous signing of 3 to 5 chained clinical signs under room lighting, on input the system has not seen.
- Sign to doctor under 1.5 s and doctor to patient under 1.2 s.
- No static A to Z and **no pre-canned buttons.**

> **Never run `python run.py --practice` on stage.** Practice mode shows labelled sample sentences from a menu. That is exactly the canned input the rules disqualify. It exists only to explain the review screen.

## 1. People and equipment

| Role | Person | Needs |
| --- | --- | --- |
| Signer (patient) | ________ | Plain top, long sleeves, hands free. Rehearsed with the drill phrases. |
| Doctor voice | ________ | Headset microphone. Speaks clearly in English. |
| Operator | ________ | Starts both servers, watches the latency table, owns the failure playbook. |
| Narrator | ________ | Delivers the script. Does not touch the laptops. |

**Laptop A (patient):** webcam, ring light, camera stand, charger, the model file.
**Laptop B (doctor):** Chrome, internet (speech captions), headset, charger.
**Network:** your own phone hotspot, tested. Venue Wi-Fi often blocks laptop-to-laptop traffic.
**Spare:** a second copy of `models/signs.onnx` and `web/src/avatar/clips.json` on a USB drive. Git does not carry them.

**Camera and light (hardware team).** Camera at eye level about 60 to 80 cm away. Both hands, shoulders and face fully in frame while signing, including when the hands rise above the head. Ring light in front at about 45 degrees, diffuse, no window or lamp behind the signer, plain wall behind. A rigid stand that does not wobble when the table is touched. Mark the sitting spot on the table.

## 2. Timeline

| When | Do |
| --- | --- |
| T-24 h | Freeze the code. Tag it: `git tag stage-1`. Final model trained and saved to the USB drive. |
| T-3 h | `python -m training.evaluate --all`. Read the report. Fix the claims in section 7 to match it. |
| Arrival | Set up the table, light and camera. Connect both laptops to the hotspot. |
| T-60 min | Run `python preflight.py --role patient` on A and `--role doctor` on B. Fix every FAIL. |
| T-30 min | Two full rehearsals with fresh drill phrases (section 5). Save both latency CSVs. |
| T-10 min | Close other programs and browser tabs. Plug in power. Turn off notifications. Disable sleep. |
| T-5 min | Start both servers, join both pages, press **Start tracking**, confirm both screens show movement. |

## 3. Start commands

Laptop A (patient). Note its network address from preflight.

```powershell
Set-Location "C:\Users\SIDDHARTH\OneDrive\Desktop\HackKumbh\_push_tmp\mauna-setu"
python run.py --lan
```

Open `http://127.0.0.1:5173/patient?room=stage` in Chrome. Press **Join call**, allow camera and microphone, then **Start tracking**.

Laptop B (doctor). Replace the address with the one preflight printed on A.

```powershell
python run.py --connect 192.168.1.12:5173
```

Open `http://127.0.0.1:5173/doctor?room=stage` in Chrome and press **Join call**. Press **Start speaking** when it is the doctor's turn.

Wear headphones or keep the doctor's laptop speaker low during setup. Both pages should show "Connected" and three green channel dots.

## 4. The four-minute script

Say what the screen shows. Do not claim anything you have not measured.

| Time | Action | What to say |
| --- | --- | --- |
| 0:00 | Narrator, facing the judges | "A deaf patient and a doctor who does not sign. Two laptops, live. Nothing you see is pre-recorded." |
| 0:20 | Signer signs a 3-sign phrase chosen by a judge from the vocabulary, hands down | "Only hand, face and body points leave the patient's browser for recognition. Nothing is sent to the doctor yet." |
| 0:50 | Patient screen shows the draft. Signer reads it and presses **Confirm and send** | "The patient checks the sentence before the doctor sees it. Medicine, allergy, pain and any 'no' always need this." |
| 1:10 | Doctor screen shows the sentence, the signs with confidence, and speaks it. Point to the latency table | "Machine time from hands down to the doctor's screen is on the table. The patient's thinking time is listed separately." |
| 1:40 | Doctor says: "Are you allergic to any medicine?" | "Captions appear as the doctor speaks, the screen flashes for the patient, and the signs follow." |
| 2:10 | Signer signs MEDICINE ALLERGY with a clear head shake | "A head shake means no. Without it, the sentence would say the opposite." The draft should read "I have no medicine allergies." Confirm. |
| 2:40 | Signer signs PAIN and points at a body area (only if rehearsed and reliable) | "Where it hurts appears on the doctor's body figure." |
| 3:00 | Patient presses **Skeleton only** | "The video is now off. The movement points still reach the doctor." Say exactly that: it shows the points travel separately from the video. It is not a network-failure test. |
| 3:20 | Show `EVAL_REPORT.md` | Read the real held-out signer figures, the intervals and the latency percentiles. Say what was not evaluated. |
| 3:50 | Close | One sentence on what is next, drawn from the limitations. |

If a judge asks for an unseen phrase, use the drill (section 5) and let them choose.

## 5. Rehearsal

Run at least ten complete rehearsals before the slot, with **fresh phrases every time**:

```powershell
python -m training.drill --n 10
```

Include at least one rehearsal with the stage signer in the room lighting you will have. Include one where the doctor speaks over mild background noise.

| # | Time | Phrases signed | Recognised correctly | Sign to doctor p95 | Doctor to patient p95 | Problems and fixes |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | | | /  | | | |
| 2 | | | /  | | | |
| 3 | | | /  | | | |
| 4 | | | /  | | | |
| 5 | | | /  | | | |
| 6 | | | /  | | | |
| 7 | | | /  | | | |
| 8 | | | /  | | | |
| 9 | | | /  | | | |
| 10 | | | /  | | | |

After each rehearsal press **Download CSV** on both laptops and keep the files in `eval/latency/`. Do not delete the bad runs. Report the whole set.

## 6. Failure playbook

| What happens | Do | Say |
| --- | --- | --- |
| The doctor page says "Waiting" | Check both rooms are `stage`, A started with `--lan`, B with `--connect`, same hotspot. Leave and rejoin on B. | Nothing. Fix quietly. |
| Call fails or "Connecting" forever | Switch both laptops to the phone hotspot. Rerun the start commands. | "Venue Wi-Fi blocks direct connections. We use a hotspot." |
| Tracking says unavailable | `python setup_tracking.py` on A (needs internet once), reload. | |
| Recognition is poor | Move the ring light, recentre the camera, raise the camera so hands stay in frame, have the signer sit at the marked spot. | |
| A sign is unsure | Let the Top-3 choices appear and pick the right one. | "When the system is not sure, it asks. It never guesses silently." |
| The wrong sentence appears | The patient discards it and signs again. Do not hide it. | "This is why the patient checks every sentence." |
| Doctor microphone captions fail | Type in the box under **Speak to the patient**. | "Typing is the fallback for noisy rooms or no internet." |
| No avatar motion | Expected until sign clips are built. The signs still appear as text chips. | "The avatar plays recorded signs. Here the signs are shown as text." |
| The laptop crashes | Restart the servers, rejoin, continue. If it cannot recover, say so. After the live attempt only, show the recorded backup video, clearly labelled as a recording. | "This is a recording. It does not replace the live test." |

## 7. Claims you may make, and the ones you may not

Use only what `EVAL_REPORT.md` and your rehearsal CSVs support.

- **May:** the held-out signer accuracy with its interval, the gloss error rate on the continuous phrases, latency percentiles with the n beside them, that the test signer was held out and the report checks it, that wrong sentences are always offered to the patient first.
- **May not:** that it is clinically reliable, that the sentence templates are validated ISL grammar, that it works on any signer or any vocabulary, that latency includes the patient's thinking time unless it does, that the video-off demo proves it works on a failing network.
- **Say openly:** the vocabulary is 45 signs, the model was trained on a small student-recorded set, the avatar has not been evaluated by Deaf users, Chrome's speech captions use Google's speech service.

## 8. Privacy and consent

Use fictional medical details only. Recordings need each volunteer's written consent, are stored as landmark numbers (not video), and should be deleted when the hackathon ends. `web/src/avatar/clips.json` and the `data/` folders are not committed because they derive from volunteers' movements. Keep them off shared drives unless everyone agrees.

## 9. After the slot

Download the final latency CSVs, regenerate the report, commit the report and `eval/`, and write down what failed so the next version fixes it.
