MAUNA Setu | Continuous local captions on Windows with an NVIDIA GPU

Already running the old benchmark?
Stop it with Ctrl+C and run these PowerShell commands on the same laptop.

   Set-Location "$HOME\mauna-gpu-test\MAUNA-GPU"
   git pull --ff-only origin gpu-setup
   .\Start.cmd

The original installation and model are reused. Reload http://127.0.0.1:8765/
after Ready appears. Continue at step 4.

First installation
1. Use Windows x64 and Python 3.12 x64 with the Python launcher.
   https://www.python.org/downloads/release/python-31210/
   Plug in the laptop. Close GPU training jobs for the baseline.
2. In PowerShell, clone the setup into a separate folder and run it.

   Set-Location $HOME
   git clone --depth 1 --single-branch --branch gpu-setup https://github.com/abhayharne/yccehackkumbh2026_Wildfire.git mauna-gpu-test
   .\mauna-gpu-test\MAUNA-GPU\Start.cmd

   If you downloaded the branch ZIP instead, extract it, open MAUNA-GPU
   and double-click Start.cmd.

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
