"""Local MAUNA speech captions and startup benchmark."""
import argparse
import asyncio
import ctypes
import io
import json
import os
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock, Thread
from statistics import median
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parent
APP = ROOT.parent / "mauna-setu"
CALL_ORIGINS = {"http://127.0.0.1:5173", "http://localhost:5173"}
HOST = "127.0.0.1"
PORT = 8765
URL = f"http://{HOST}:{PORT}"
DLL_HANDLES = []
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")


def windows_cuda():
    site = Path(sys.prefix) / "Lib" / "site-packages" / "nvidia"
    for name in ("cudart64_12.dll", "nvrtc64_120_0.dll", "cublasLt64_12.dll", "cublas64_12.dll"):
        dll = next(site.rglob(name), None)
        if dll is None:
            raise SystemExit(f"Missing {name}. Reinstall requirements.txt in .venv.")
        os.environ["PATH"] = str(dll.parent) + os.pathsep + os.environ["PATH"]
        DLL_HANDLES.append(os.add_dll_directory(str(dll.parent)))
        DLL_HANDLES.append(ctypes.WinDLL(str(dll)))


def load(args):
    if sys.platform == "win32" and args.device == "cuda":
        windows_cuda()
    import ctranslate2
    from faster_whisper import WhisperModel

    precision = "int8"
    if args.device == "cuda":
        if ctranslate2.get_cuda_device_count() < 1:
            raise SystemExit("No CUDA device detected. Check nvidia-smi and README.txt.")
        supported = ctranslate2.get_supported_compute_types("cuda")
        precision = "int8_float16" if "int8_float16" in supported else "float16"
        if precision not in supported:
            raise SystemExit(f"Unsupported CUDA compute types {supported}")
    print(f"Loading Whisper {args.model} on {args.device} ({precision}).")
    directory = Path(args.model)
    if not directory.is_dir():
        directory = ROOT / "weights" / args.model
        if not (directory / ".complete").exists():
            from huggingface_hub import snapshot_download
            print("Downloading model from Hugging Face. This can take several minutes.")
            snapshot_download(f"Systran/faster-whisper-{args.model}", local_dir=directory,
                              allow_patterns=["config.json", "model.bin", "tokenizer.json",
                                              "vocabulary.*", "preprocessor_config.json"])
            (directory / ".complete").touch()
    return WhisperModel(str(directory.resolve()), device=args.device, compute_type=precision,
                        cpu_threads=4, local_files_only=True)


def recognize(model, data, language, *, pcm=False, draft=False):
    from faster_whisper import decode_audio
    import numpy as np

    start = perf_counter()
    if pcm:
        # Browser worklet sends mono, signed 16-bit little-endian samples.
        if len(data) % 2 or not 8000 <= len(data) <= 320000:
            raise ValueError("Invalid 16 kHz audio length")
        audio = np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768
    else:
        audio = decode_audio(io.BytesIO(data))
    seconds = len(audio) / 16000
    if not 0.25 <= seconds <= 10 or np.max(np.abs(audio)) < 0.005:
        raise ValueError("No usable speech in this audio segment.")
    decode_done = perf_counter()
    if pcm:
        # The browser detects energy. Reject non-speech such as fans or keyboard
        # noise with the bundled Silero model before sending anything to Whisper.
        from faster_whisper.vad import get_speech_timestamps
        if not get_speech_timestamps(audio, threshold=0.35, min_speech_duration_ms=100):
            return dict(text="", audio_s=round(seconds, 2), inference_ms=0,
                        server_ms=round((perf_counter() - start) * 1000))
    segments, _ = model.transcribe(audio, language=language,
                                   task="translate" if language == "hi" else "transcribe",
                                   temperature=0, beam_size=1 if draft else 3, without_timestamps=True,
                                   condition_on_previous_text=False)
    text = "".join(s.text for s in segments).strip()
    end = perf_counter()
    return dict(text=text, audio_s=round(seconds, 2),
                inference_ms=round((end - decode_done) * 1000),
                server_ms=round((end - start) * 1000))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def reply(self, code, value, mime="text/html; charset=utf-8"):
        html = isinstance(value, bytes)
        body = value if html else json.dumps(value).encode()
        self.send_response(code)
        self.send_header("Content-Type", mime if html else "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        origin = self.headers.get("Origin")
        if origin in CALL_ORIGINS and self.path in ("/ready", "/hi", "/en"):
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
            if self.command == "OPTIONS":
                self.send_header("Access-Control-Allow-Methods", "POST")
                self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Mauna, X-Mauna-Draft")
                self.send_header("Access-Control-Max-Age", "600")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; connect-src 'self'; style-src 'unsafe-inline'; "
                         "script-src 'self'; worker-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass  # The doctor can mute or leave while Whisper is running.

    def do_OPTIONS(self):
        if (self.headers.get("Host") != f"{HOST}:{PORT}" or
                self.headers.get("Origin") not in CALL_ORIGINS or
                self.headers.get("Access-Control-Request-Method") != "POST" or
                self.path not in ("/hi", "/en")):
            return self.reply(403, {})
        self.reply(200, {})

    def do_GET(self):
        if self.headers.get("Host") != f"{HOST}:{PORT}":
            return self.reply(404, {})
        if self.path == "/ready":
            return self.reply(200, {"ready": True})
        if self.path in ("/phrases.mjs", "/capture.mjs", "/speech-client.mjs"):
            return self.reply(200, (APP / "web" / "src" / self.path[1:]).read_bytes(), "text/javascript")
        if self.path == "/live.mjs":
            return self.reply(200, (ROOT / self.path[1:]).read_bytes(), "text/javascript")
        if self.path == "/":
            return self.reply(200, (ROOT / "index.html").read_bytes())
        self.reply(404, {})

    def do_POST(self):
        if (self.headers.get("Host") != f"{HOST}:{PORT}" or
                self.headers.get("Origin") not in {URL, *CALL_ORIGINS} or
                self.headers.get("X-Mauna") != "1" or
                (self.headers.get("Origin") != URL and self.headers.get_content_type() != "audio/x-mauna-pcm")):
            return self.reply(403, {})
        if self.path not in ("/hi", "/en"):
            return self.reply(404, {})
        length = self.headers.get("Content-Length", "")
        if not length.isdecimal() or len(length) > 7 or not 0 < int(length) <= 1000000:
            return self.reply(413, {"error": "Invalid clip size."})
        data = self.rfile.read(int(length))
        try:
            pcm = self.headers.get_content_type() == "audio/x-mauna-pcm"
            with self.server.inference:
                result = recognize(self.server.model, data, self.path[1:], pcm=pcm,
                                   draft=pcm and self.headers.get("X-Mauna-Draft") == "1")
        except (ValueError, EOFError, IndexError):
            return self.reply(400, {"error": "No usable audio. Try another phrase."})
        except Exception as exc:
            print("Processing failed", type(exc).__name__)
            return self.reply(500, {"error": "Processing failed. Check the terminal."})
        self.reply(200, result)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--call", action="store_true", help="also serve the video call on loopback")
    parser.add_argument("--connect", metavar="HOST:PORT", help="join a patient laptop's signaling host")
    parser.add_argument("--benchmark", action="store_true", help="time three extra runs before listening")
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cuda")
    parser.add_argument("--model", default="medium", help="medium, small or a local model directory")
    args = parser.parse_args()
    if args.model not in ("medium", "small") and not Path(args.model).is_dir():
        parser.error("Choose medium, small or a local model directory.")
    model = load(args)
    data = (ROOT / "sample.wav").read_bytes()
    print('Warming up with synthetic speech. Expected "Hello, can you hear me clearly?"')
    recognize(model, data, "en")
    if args.benchmark:
        results = [recognize(model, data, "en") for _ in range(3)]
        print("Sample caption:", results[-1]["text"] or "(empty)")
        print("Warm median over 3 runs on", results[-1]["audio_s"], "seconds of English")
        for key in ("inference_ms", "server_ms"):
            print(key, median(r[key] for r in results))
    with ThreadingHTTPServer((HOST, PORT), Handler) as server:
        server.inference = Lock()
        server.model = model
        if args.call or args.connect:
            sys.path.insert(0, str(APP))
            from signaling.server import main as serve_call
            args.port, args.lan = 5173, False
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                print("Whisper ready. Use the doctor link below. Ctrl+C stops both services.")
                asyncio.run(serve_call(args))
            except KeyboardInterrupt:
                pass
            except OSError as exc:
                parser.error(f"Cannot start the call on port 5173. Stop other call servers first. {exc}")
            finally:
                server.shutdown()
                worker.join()
            return
        print(f"Ready. Open {URL}/ in Chrome or Edge on this computer. Ctrl+C to stop.")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
