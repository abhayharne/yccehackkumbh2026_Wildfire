# MAUNA Setu | HackKumbh MED-04

## Side-by-side call demo

From `mauna-setu`, run the following commands in a Python environment.

    python -m pip install -r requirements.txt
    python demo_server.py

Open [the local demo](http://127.0.0.1:5198/) in one browser tab. The patient requests a call and the doctor answers automatically. Use **Restart demo** to repeat the flow. To use a different port, run `python demo_server.py --port 5200` and open the URL printed in the terminal. Stop the server with Ctrl+C.

| View | What to try |
| --- | --- |
| Video call | Watch the two test streams and check both WebRTC transport indicators. |
| Chat | Send text from either side and check that it reaches the other view. |
| Captions & signs | Type in the doctor panel and choose **Show to patient**. Check the patient's recent captions and sign words. |
| Movement | Compare sample hand and body coordinates on both sides. Toggle **Skeleton only** to pause the patient's outgoing video. |
| Latency | Check clock synchronization, inspect the measured samples and download a CSV. |

This separate loopback process uses synthetic video, silent audio and sample coordinates. It blocks device access, skips the local recognizer and excludes recorded avatar clips. It demonstrates real WebRTC connections, data exchange and typed captions. It does not measure live recognition or speech. The demo automatically provides access to its own doctor dashboard. Use only fictional details and keep this server on your computer. For a real camera call use the separate consultation launcher below.

## Secure consultations

This replaces all demo room, counterpart link, --lan and --connect instructions below. Legacy browser tests that use demo rooms need invitation fixtures. Keep existing tracking setup. From mauna-setu with requirements installed, run

    python tests/test_secure_call.py -v
    python signaling/server.py

The default is a single-machine loopback demo. For two devices on a reachable network use a trusted certificate matching your hostname and the exact browser origin, for example

    python signaling/server.py --origin https://calls.example.org:5173 --cert fullchain.pem --key private.pem

Keep the server terminal private. Give the dashboard code only to the assigned doctor through a verified channel. The doctor opens /dashboard and signs in once per dashboard session. Leave this tab open for incoming calls. The patient opens / and taps Start video call. Once camera and microphone access is allowed, the server binds a fresh appointment to that same WebSocket. The patient never receives an invitation link or code. Only the signed-in dashboard receives the doctor invitation in an incoming call dialog. Answer opens the call in the same tab and requests media access. Return to /dashboard and sign in again after a call. There are no background notifications.

This demo supports one doctor and up to 32 in-memory appointments. Anyone who can open the patient app can request one. No patient identity check, scheduling, persistence or anti-spam service is included. Restarting resets all appointments and rotates the dashboard code. The consultation and doctor invitation expire after one hour or when either participant disconnects. Refreshing ends the current call. No TURN service is configured.

The status panel reports invitation checks and browser transport state. Each new peer connection negotiates WebRTC media and data channel protection. Closing releases browser-managed key state. The app cannot attest memory erasure. The service trusts the operator, signaling server and delivered JavaScript. The patient seat cannot be claimed from a second connection. Keep the dashboard code private. There is no account authentication or independent peer fingerprint verification. Use synthetic data until identity integration and deployment review are complete.

The optional local recognizer uses a separate loopback WS connection outside peer encryption. Review local processing, recordings and speech services before enabling them. The peer security indicator does not cover those services. See [WebRTC security architecture](https://www.rfc-editor.org/rfc/rfc8827).

## Pretrained Indian Sign Language recognition

The patient host runs AI4Bharat OpenHands INCLUDE ST-GCN locally using ONNX Runtime on CPU. It recognises 263 isolated signs. On a fresh checkout run the following from the mauna-setu folder in PowerShell.

```powershell
python -m pip install -r requirements.txt numpy onnxruntime
python setup_tracking.py
python setup_openhands.py
python run.py --openhands
```

The setup caches the original release archives and the converted model under models/openhands, ignored by Git. The original video dataset is unnecessary for inference. The default launcher prefers the clinical model if one exists, then falls back to the installed OpenHands model. Use --openhands to select it explicitly. For a two-machine test add --lan on the patient host and use the existing --connect command on the doctor's machine.

1. Open the [patient](http://127.0.0.1:5173/patient?room=demo) and [doctor](http://127.0.0.1:5173/doctor?room=demo) pages in Chrome. Join both with camera and microphone permissions. Mute audio on a shared laptop to avoid feedback.
2. In the patient view press **Start tracking**. Wait for the tracking status and make sure your hands, face and shoulders fit inside the camera frame.
3. Use **Start sign**, perform a single sign, then press **Finish sign**. The server uses 8 to 180 frames. Try HELLO, THANK YOU or DOCTOR. The complete vocabulary is available in the panel.
4. Choose a candidate and confirm explicitly to send the selected label. Discard if the correct word is missing. The scores are relative model outputs. Even an unknown gesture can produce a high score.

This mode bypasses clinical sentence templates and automatic approval. It cannot recognise HEAD, PAIN, FEVER or ALLERGY. COLD is an adjective in the source vocabulary. This model has no demonstrated clinical accuracy. The normal WebRTC video and skeleton sharing controls still apply. The separate 27-point model input stays on localhost.

The adapter uses two-dimensional MediaPipe pose and hand points, the original minimal_27 order, clip-level shoulder centring and scaling, and the sorted training Word IDs. Each graph layer uses the release adjacency and learned importance weights. The conversion does not require PyTorch. Setup checks both archive SHA-256 values and reads a restricted set of checkpoint tensor records. To test the converted graph against an independent Paddle implementation run the Python suite with the training dependencies and the installed model. For the two-browser checkpoint test set TEST_OPENHANDS=1 in the environment before running node tests/call.cjs.

### Credits

- [AI4Bharat OpenHands](https://github.com/AI4Bharat/OpenHands) by Selvaraj et al., [paper](https://arxiv.org/abs/2110.05877), [release checkpoints_v1](https://github.com/AI4Bharat/OpenHands/releases/tag/checkpoints_v1). This project converts the ST-GCN checkpoint to ONNX and implements a local adapter. See the [upstream license](https://github.com/AI4Bharat/OpenHands/blob/main/LICENSE.txt).
- [INCLUDE](https://doi.org/10.1145/3394171.3413528) by Sridhar et al. (2020), the Indian Sign Language dataset used for the released weights.


## Steps 11 and 12 | Evaluation and stage readiness

See [ROUND_6.md](ROUND_6.md) and [STAGE_RUNBOOK.md](STAGE_RUNBOOK.md). `python -m training.evaluate --all` rebuilds [EVAL_REPORT.md](EVAL_REPORT.md) from the recordings, model and latency files that exist, and says plainly what it could not compute. The committed report has no figures yet because there are no real ISL recordings or trained model. `python preflight.py --role patient|doctor` checks a laptop before the demo and `python -m training.drill` draws unseen phrases for rehearsal. Plan B (CTC) was not built.

## Steps 8, 9 and 10 | Return path, accessibility and latency

See [ROUND_5.md](ROUND_5.md). The doctor's speech (or typed text) reaches the patient as high-contrast captions, an alert flash, an ordered list of signs and a skeleton avatar that replays recorded signs. The patient's confirmed sentences reach the doctor with their signs and confidence and are read aloud. Both screens show a live latency table with CSV export. The avatar needs recorded signs and `python -m training.build_avatar_clips`. Latency has been measured only on one computer with the recogniser bypassed.

## Steps 6 and 7 | Movement cues and sentence review

Run python run.py --practice from this folder for a labelled local demonstration with sample inputs. See [ROUND_4.md](ROUND_4.md) for the patient and doctor links, judge questions, safety rules and test commands. Run python -m recognizer.practice for a camera-free text preview. Real ISL inference still needs a trained checkpoint.

## Steps 4 and 5 | Sign recognition

See [ROUND_3.md](ROUND_3.md) for the training commands, motion segmentation and judge preparation. The implementation includes a CNN, a bidirectional GRU and attention. The local receiver displays unconfirmed glosses on the patient side when a trained ONNX model is present. Real ISL training and evaluation require recorded examples. Tests use temporary synthetic patterns.

## Steps 2 and 3 | Capture and data collection

See [ROUND_2.md](ROUND_2.md) for tracking, recording, dataset import, tests and judge questions. Run `python run.py` inside this folder to launch the current build. The first run needs internet for the model. Use `python setup_recording.py` for the separate capture environment.

The instructions below document the original call-only milestone.

## Round 1 · Steps 0 and 1

Two people can join as patient and doctor, preview their cameras, speak, see each other and type messages. Use fictional details on a trusted private network. This prototype has no identity verification, room password, or TLS for LAN signaling. It has no sign recognition, clinical translation or latency measurement yet.

### Run on this laptop

Open PowerShell inside the mauna-setu folder. Run only the following command. Keep the terminal open.

```powershell
python signaling/server.py
```

1. Open [Patient](http://127.0.0.1:5173/patient?room=demo) and [Doctor](http://127.0.0.1:5173/doctor?room=demo) in Chrome. Each link goes to this computer.
2. Wear headphones or mute the microphones to avoid a feedback loop. Press **Join call** in both tabs and allow camera and microphone access. Some cameras only allow one application at a time.
3. Check both previews and both incoming videos. Look for **Connected** and three green indicators. Send a message each way. Try **Mute**, **Stop video**, and **Leave**. Rejoin. Leaving clears the chat.
4. Stop the server with Ctrl+C.

### Run on two physical laptops

Use the same private Wi-Fi or hotspot with device-to-device traffic allowed. Put this folder on both computers. Each needs Chrome, Python 3.10+ and the websockets package. On a fresh computer with internet access, run `python -m pip install -r requirements.txt` in the project folder. No Node installation is required to run a call.

**Laptop A** hosts the room. Run the following command.

```powershell
python signaling/server.py --lan
```

Open the patient link printed in the terminal. If the firewall asks, allow access only on a trusted private network. Find the host's Wi-Fi IPv4 address with `ipconfig`. Virtual network adapters may also appear in the list.

**Laptop B** connects to the host. Use the command printed on laptop A with its Wi-Fi address. For example, if A is 192.168.1.12, B runs the following command.

```powershell
python signaling/server.py --connect 192.168.1.12:5173
```

Open the **doctor** link printed on B. Both links use 127.0.0.1 because both browsers are served locally. The Python process on B forwards the signaling messages to A. Both people must use the same room and different roles. For another room, replace demo in both URLs with the same short identifier. Use no identifying information.

**Physical demo checklist**

- Each person sees themselves and a distinct moving remote image.
- Say a different number into each microphone and ask the other person to repeat it back.
- Send a typed message both ways. Check mute, camera toggle, leave and rejoin.
- Repeat on the actual venue network. The automated tests use synthetic streams on one computer.

**Troubleshooting**

| Symptom | Check |
| --- | --- |
| Waiting | Same room spelling, opposite roles and B using --connect. Two independent default servers cannot match rooms. |
| Camera blocked | Use the printed local link, check Chrome site permissions and close any other camera app. |
| No sound | Check mute and output device. Click Play incoming call if Chrome asks. |
| Host unreachable | Recheck A's address, port, private firewall rule and Wi-Fi client isolation. |
| Connecting, then failed | The peers need a direct network path. Try a private hotspot. No external STUN or TURN service is configured. |
| Seat taken | Leave the older tab or choose a fresh room together. |

### How to explain it to judges

**Opening line.** “We built the communication layer for a two-way Indian Sign Language consultation. The patient and doctor can already see, hear and message each other. We have separate channels ready for motion data and timing.”

**What happens after Join?** The browser asks for permission through getUserMedia and returns a MediaStream with an audio track and a video track. We render it locally with muted audio to prevent self-playback. The two browsers register their roles and room on the Python WebSocket server. Each adds its tracks to an RTCPeerConnection.

**What is signaling?** It is the exchange of connection details. When both roles arrive, the patient browser creates an offer. The doctor reads it and returns an answer. Both exchange ICE candidates. The signaling server relays these setup messages. Media and chat travel over the established WebRTC connection.

**Why always let the patient create the offer?** If both browsers offer simultaneously their negotiations can collide. A fixed initiator also avoids duplicate data channels. The doctor can still join first.

**What are SDP and ICE?** Session Description Protocol describes proposed media formats, tracks and connection information. Interactive Connectivity Establishment tests candidate network paths. An ICE candidate is a possible address and transport the peer can try. We serialize incoming operations so a candidate is processed after its corresponding remote description.

**Why three data channels?** A delayed wrist position is quickly replaced by a newer frame. The kp channel allows out-of-order delivery with zero retransmissions. A missed word can change meaning, so msg uses reliable, ordered delivery. The reliable ping channel is reserved for timing probes. Only msg currently carries application messages. The channels share one peer connection and can all fail together.

**Why use both WebSocket and WebRTC?** WebSocket carries small setup messages through Python. WebRTC handles media and data between the browsers, with no media relay in this build. We keep signaling open for room membership and peer departure. A signaling disconnect ends this prototype's call.

**What does the server store?** It holds room membership in memory. The application does not save recordings or message history to disk. A room name does not authenticate anyone. LAN signaling uses plain WebSocket, so do not use real patient information.

**Why does localhost matter?** Chrome permits microphone and camera use in a trusted local browser context. An ordinary HTTP page served from another laptop's private IP can lose that permission. Serving each page locally avoids changing browser security flags.

**Can this work without internet?** The call needs a working local route, and dependencies must already be installed. The call loads no CDN scripts. Across different networks STUN can help discover reachable addresses, and TURN can relay traffic if a direct connection fails. Neither is configured here.

**Does turning off video prove that signing still works?** No. This round disables the camera track. Later work will need a separate local capture path for keypoints before pausing outgoing video. The current demo proves that chat can remain available independently of video.

**What performance can we claim?** We tested audio receipt, video decoding and channel behavior with simulated devices. There are no measured latency percentiles or recognition accuracy results yet.

### Code map

| File | What to explain |
| --- | --- |
| signaling/server.py | Serves an allowlist of web files, pairs roles in rooms, forwards negotiation messages and provides the second laptop relay. |
| web/index.html and web/src/style.css | Camera panels, controls, chat, and connection indicators. |
| web/src/app.js | Camera permissions, local preview, buttons, text rendering and device cleanup. |
| web/src/webrtc.js | Offer, answer, ICE, tracks, and the three data channels. |
| tests/call.cjs | Runs Chrome with synthetic video and audio, verifies incoming WebRTC statistics and checks chat and room behavior. |
| requirements-ml.txt | Separate planned ML dependencies. Install later in an isolated environment with internet access. |

### Repeat the automated checks

Install Node 18+ and Chrome and install the Python call dependency above. In a fresh copy install the test dependency with `npm.cmd install`. Then run `npm.cmd test`. The test starts its own temporary servers on ports 15173 and 15174. Run on a private network. The test closes the browsers and servers on exit. It supplies each tab with a moving test pattern and audio tone. Set the environment variable CHROME_DEVICES to 1 to exercise Chrome’s simulated device driver instead. In this environment that driver sometimes disconnected during a test.
