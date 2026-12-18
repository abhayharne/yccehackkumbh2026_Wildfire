MAUNA Setu | Local speech benchmark for Windows with an NVIDIA GPU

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
3. Wait for Ready. Look for "on cuda" and "inference_ms" in the terminal.
   The first run warms up the model. The median is from three more runs of
   a synthetic English greeting generated using eSpeak NG.
4. Open http://127.0.0.1:8765/ in Chrome or Edge on this laptop.
   Allow microphone access. Choose Hindi or Hinglish, click Start recording,
   say "Kya aapko chest mein pain hai?" and click Stop and translate.
   Check that the caption asks about chest pain. Try several different phrases.
   Try "Aaj raat yeh dawa mat lena" and check the negative survives.
   Switch to English and try "Do you have a fever?" Check fever vs femur.
5. Share the terminal's warm median and the page's Stop to reply times for
   the test phrases, along with any wording errors. Use fictional speech.
   Ctrl+C in the terminal stops the server.

What this measures
- inference_ms includes speech feature extraction and model decoding.
- server_ms also includes audio decoding. Stop to reply includes finalizing
  the recording, local HTTP, and server processing. Recording time is excluded.
- This is one completed phrase per request. It is separate from the call,
  sign recognition and the avatar. It does not measure live call latency.
- Only this laptop can connect. No intentional recording or transcript storage.
  Leave this server on loopback. It has no authentication for network access.
- This prototype can miss words or change medical meaning. Do not use it
  for patient care or automatically feed its output to a signing avatar.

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
