MAUNA Setu | Continuous local captions on Windows with an NVIDIA GPU

Already running the old benchmark?
Stop it with Ctrl+C and run these PowerShell commands on the same laptop.

   Set-Location "$HOME\mauna-gpu-test\MAUNA-GPU"
   git pull --ff-only origin gpu-setup
   .\Start.cmd --call

The launcher reuses the existing model and installs the WebSocket dependency
if needed. Keep both MAUNA-GPU and mauna-setu in this checkout.

One laptop demo
1. Close any other servers using ports 5173 and 8765. Run the command above.
2. After warm-up, open both links in Chrome or Edge on the GPU laptop.
   http://127.0.0.1:5173/doctor?room=demo
   http://127.0.0.1:5173/patient?room=demo
   Before joining, choose a sample on the patient page and click Preview signs.
   The local 3D demo has five unverified movements. No extra setup is needed.
   If the preview is missing, check that WebGL 2 is available in the browser.
3. Join both views. Allow the camera and microphone. Use headphones to
   avoid feedback. The doctor can select local Hindi/Hinglish translation
   or English transcription and click Start captions under Speak to the patient.
4. Draft text can change. After a pause the patient gets the English caption.
   The sign panel shows draft glosses for supported phrases. Long splits,
   interrupted phrases and detected medication instructions use captions only.
   Try typing "Do you have a headache?" under Speak to the patient and
   click Show to patient. Expect HEAD then PAIN. "Do you have a fever?"
   plays YOU then FEVER. "Hello" waves. Read the full caption every time.
   The 3D demo uses hand-authored gestures. A fluent ISL signer still needs
   to check them. Other phrases use text unless a full set of local recordings
   is available for skeleton playback. This launcher starts signaling and speech.
   It does not start the patient's landmark recognition process.
5. Stop captions releases the speech processor but leaves the call running.
   Mute stops captions immediately. After unmuting, click Start captions again.
   Leave releases the call microphone. Ctrl+C stops both servers.

Two laptops on a trusted private network
Use the gpu-setup branch on both machines. Pick the same room name.
- Patient laptop, from mauna-setu with call dependencies installed
    python run.py --lan
  For a captions-only demo with no patient recognition service, use
    python signaling/server.py --lan
- Doctor GPU laptop, from MAUNA-GPU, replace PATIENT_IP with the address
  printed by the patient server. Run this instead of the one-laptop command.
    .\Start.cmd --call --connect PATIENT_IP:5173
- Each person opens their own 127.0.0.1 link above. The relay forwards call
  signaling. The doctor's microphone feeds local Whisper on port 8765.
  Do not expose 8765 to the LAN. The call still shares normal WebRTC audio
  and video. Captions travel over the message data channel. A room name does
  not authenticate people. Use fictional speech only.
- The online browser speech option may send audio to a third party.
  A local Whisper error never switches to that option automatically.
- If another doctor call server is already running on localhost port 5173,
  use .\Start.cmd without --call to start just Whisper beside it.

First installation and standalone mode
1. Use Windows x64 and Python 3.12 x64 with the Python launcher.
   https://www.python.org/downloads/release/python-31210/
   Plug in the laptop. Close GPU training jobs for the baseline.
2. In PowerShell, clone the setup into a separate folder and run it.

   Set-Location $HOME
   git clone --depth 1 --single-branch --branch gpu-setup https://github.com/abhayharne/yccehackkumbh2026_Wildfire.git mauna-gpu-test
   .\mauna-gpu-test\MAUNA-GPU\Start.cmd

   If you downloaded the branch ZIP instead, extract it, open MAUNA-GPU
   and double-click Start.cmd. For call mode, run .\Start.cmd --call in PowerShell.

   The launcher creates a private Python environment with CUDA 12 runtime
   libraries and downloads Systran/faster-whisper-medium from Hugging Face.
   Allow about 2.3 GB of downloads and several GB of free disk space.
   Run Start.cmd from the same folder on later launches to reuse the files.
3. Wait for Ready. The model warms up once with a synthetic greeting.
4. Open http://127.0.0.1:8765/ in Chrome or Edge on this laptop.
   Choose Hindi or Hinglish for translation to English, or choose English
   for transcription. Click Start listening once and allow the microphone.
   Speak naturally. Brief pauses finish captions automatically. Keep the
   tab open. Stop listening turns off the mic and finishes pending captions.
   Clear captions removes the text and discards the current partial phrase.

How continuous captioning works
- The microphone stays open until stopped. A browser worklet captures mono
  16 kHz audio. The page keeps a brief lead-in and sends short audio segments
  to the local server. A 420 ms quiet period normally ends a phrase.
- While speaking, the browser requests an optional draft about every 1.6 s
  if inference is free. Drafts can change. Only completed segments enter
  the on-screen history. Long uninterrupted speech splits after at most
  9 seconds. A split can cut a word or change context. Check the wording.
- The built-in Silero speech detector filters noise before Whisper runs.
  A loud room can delay segmentation and very quiet speech can be missed.
  At most four completed phrases wait behind an active request. If the queue
  fills, listening stops with a warning. Repeat the missed phrase.
- Last voice to reply estimates the time from the last loud frame to the
  caption response including the pause, queue and local processing. Server
  time includes speech detection and inference. Neither measures call latency.
- This standalone page has no call or avatar connection. Audio stays local.
  Up to 12 captions stay in memory. No audio or transcripts are written to disk.
  Keep the server on loopback. Use fictional speech only. This prototype
  can miss words or change medical meaning and is unsuitable for patient care.
- Ctrl+C in PowerShell stops the server. To run the optional three-run
  benchmark with the synthetic English sample, start the server with
  .\.venv\Scripts\python.exe server.py --benchmark

Troubleshooting
- If DLL loading fails, check the x64 Microsoft Visual C++ runtime:
  https://aka.ms/vs/17/release/vc_redist.x64.exe
  If Python isn't found, install Python 3.12 x64 and reopen Start.cmd.
- If model download fails, check access to huggingface.co and retry Start.cmd.
- For a smaller GPU model, open PowerShell in this extracted folder after
  package setup and run the following (separate download, retest accuracy):
  .\.venv\Scripts\python.exe server.py --model small
- For an explicit CPU comparison run:
  .\.venv\Scripts\python.exe server.py --device cpu
