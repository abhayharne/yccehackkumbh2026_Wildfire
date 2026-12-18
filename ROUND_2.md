# MAUNA Setu | Steps 2 and 3

## What works and what still needs testing

The browser can send landmarks independently of video. Tests used synthetic landmarks with real Chrome WebRTC connections, a local Python WebSocket receiver, a moving remote canvas and a generated video clip. This verifies the data path. Real MediaPipe inference, the public dataset import, and real signer recordings still need an internet-connected setup and people. No sign classifier or sign-to-English translation is included yet.

## Step 2 | Movement tracking

Run these commands in PowerShell inside mauna-setu. Use Python 3.12. The call dependencies from Round 1 are already present on the development laptop. On a fresh computer run the first command too.

```powershell
python -m pip install -r requirements.txt
python run.py
```

The first run downloads the MediaPipe browser runtime and model into web/vendor. Later calls reuse them. If tracking assets fail, the ordinary call stays available. Run `python setup_tracking.py` when online and reload. If port 8000 or 5173 is occupied, stop the older MAUNA server first.

1. Open [patient](http://127.0.0.1:5173/patient?room=demo) and [doctor](http://127.0.0.1:5173/doctor?room=demo) in Chrome. Use headphones. Two physical laptops work best. On the same laptop keep both tabs visible in separate windows.
2. Join both sides. The patient scrolls below the call and clicks **Start tracking**. Keep both hands, face and shoulders in view. Check the patient preview, the local receiver status and the doctor's movement panel.
3. Click **Skeleton only**. The outgoing video sender detaches. Local capture continues, so the remote panel should still follow finger movement. The remote video element may hold its last frame. Audio and text remain available. Try **Resume video sharing**.
4. **Stop tracking** stops sending landmarks. The remote panel clears after 1.5 seconds without data. **Stop video** also disables the camera track for tracking. **Leave** releases the devices.
5. On two laptops run `python run.py --lan` on A, the patient. On B run `python run.py --connect A_IP:5173` with A's Wi-Fi IPv4 address in place of A_IP. Open the patient link on A and doctor link on B. The doctor's laptop needs only the call dependencies. Use a trusted private network and fictional details. The room name is not authentication.

## Step 3 | Collecting real examples

The separate collection program requires a GUI, a webcam and consent. Close the video call before running it. This folder is on OneDrive, so check folder sync and agree on storage with volunteers first. Use an unsynced local copy if necessary. Landmark arrays can still reveal personal movement patterns.

### One-time setup for the recording laptop

```powershell
python setup_recording.py
```

This creates .venv-record with compatible NumPy, OpenCV and MediaPipe packages, checks the shared model, and tries to open the detector. Keep it separate from the call environment.

### First practice recording

After the volunteer agrees, practice the sign with a fluent ISL signer or a verified dictionary example. Treat the English labels and gloss orders as prompts for review. They do not certify correct ISL. Use fictional examples throughout.

```powershell
.\.venv-record\Scripts\python.exe training\record_clinical.py --signer S01 --label HEAD --target 1 --consent
```

Press Space to start a three-second countdown, then sign naturally for two seconds. Press S to keep a correct attempt, R to retry or Q to quit. The mirrored preview is for the signer. Extraction uses the original image. A kept attempt creates data/clinical/S01/HEAD/001.npy. Only the landmark sequence is saved. A quick quality check rejects short clips and poor visibility. The person reviewing must still verify the meaning.

### Full collection

```powershell
.\.venv-record\Scripts\python.exe training\record_clinical.py --signer S01 --consent
.\.venv-record\Scripts\python.exe training\record_clinical.py --progress
```

Use one consistent ID per volunteer. Repeat with S02 through S05. The recorder resumes from saved counts. S01, S02 and S03 form the training group, S04 is reserved for validation, S05 for testing only. The default plan is 45 signs × 20 trials × 5 people = 4,500 isolated clips. It is a collection target, not a result. Vary distances, clothing and lighting. Limit fatigue by recording in blocks.

Ask S05 to record 15 continuous prompts without deliberate pauses, up to six seconds each. Rehearse the timing first. Keep entire signs in the window. Head shake and raised eyebrows appear in the prompt when specified.

```powershell
.\.venv-record\Scripts\python.exe training\record_clinical.py --signer S05 --phrases --consent
```

For a single prompt use --label P04 instead of --phrases. Files go in data/phrases/S05/P04. Avoid tuning any decisions using S05. The vocabulary includes MONTH, GIVE and TAKE to cover all 15 prompts.

### INCLUDE-50

AI4Bharat publishes [split manifests](https://github.com/AI4Bharat/INCLUDE/tree/master/train_test_paths) and [video download instructions](https://huggingface.co/datasets/ai4bharat/INCLUDE). The manifests are labels and file paths. The video archives are separate. Start with the smaller INCLUDE-50 subset.

```powershell
python training/include_data.py
python training/include_data.py --download
.\.venv-record\Scripts\python.exe training\extract_keypoints.py --limit 3
.\.venv-record\Scripts\python.exe training\extract_keypoints.py
```

The first command downloads the official manifests and estimates network transfer. Check disk space and bandwidth before the second command. The archives may contain many videos outside the selected subset, so even INCLUDE-50 can require downloading most of the full dataset. The importer checks Zenodo archive checksums, retains selected clips and discards temporary archives. If you already have the archives and split files, supply --archives followed by their ZIP folder. Alternatively pass --videos followed by the root folder of already extracted category folders to the extractor. Use --dataset include on both tools for the full set.

Outputs go to data/include/keypoints/include50 under the original train, val and test partitions. The extractor reports missing, unreadable and low-visibility clips. Resolve quality issues before claiming complete evaluation. Report any exclusions. Keep public and volunteer data provenance separate.

## Hackathon oral defence

**What does MediaPipe do?** It estimates landmarks from images. Our app selects an ordered subset. Recognizing a word from a sequence of these coordinates requires another model, which comes later.

**What exactly travels over the network?** A frame contains 42 hand points, 11 upper-body points and 30 face points. Each has x, y and relative z. Image x and y refer to image width and height. Relative z does not give a calibrated distance in centimetres across all parts.

**How large is one packet?** Three coordinates per point give 249 values. Four group visibility flags distinguish missing points from zeros. We prepend version, elapsed milliseconds and aspect ratio. That makes 256 float32 numbers × 4 bytes = 1,024 bytes. At 20 frames per second the raw payload is 20 KiB/s or 163.84 kbit/s before network overhead. This is a calculation, not a measured speed.

**Why are saved arrays only 253 columns?** The three transport fields are omitted. Each row contains four flags and 249 coordinates. Different clips can have different numbers of rows. The browser and Python both read web/src/layout.json. No normalization or training is performed in this round.

**How do you prevent lag?** We process newly decoded frames without queuing them. The sender skips frames if the channel already has a backlog. The doctor ignores stale timestamps. The timestamp is local to this call. It cannot measure one-way network latency on its own.

**Will it work on a bad network?** The demonstration isolates outgoing video from the keypoint stream. Both share a network connection. Real packet loss and a complete disconnect require separate tests. A successful video pause does not prove operation under network failure.

**Why five signers?** A random frame split can put nearly identical movements from one recording into both training and testing. Reserving an entire person gives a stronger check on whether the model can generalize to an unfamiliar signer. A small held-out group limits the conclusions.

**Why isolated and continuous examples?** Isolated clips teach vocabulary. Continuous examples include transitions between signs, where word boundaries can be difficult to locate. These 15 held-out phrases are for later evaluation.

## Repeatable checks

From the project root, run the following. The browser check needs Chrome, Node, playwright-core and Python websockets. The Python check needs OpenCV and NumPy. No physical camera is used during tests.

```powershell
npm.cmd test
python -m unittest discover -s tests -v
```

In a fresh copy run npm.cmd install first. Tests supply synthetic model outputs only inside Playwright. They do not write artificial training records into the dataset. Stop the call server before the tests so port 8000 is free.
