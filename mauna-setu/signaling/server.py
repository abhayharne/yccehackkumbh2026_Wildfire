"""Local call page and two-party WebRTC signaling. No recordings or chat logs."""
import argparse
import asyncio
import json
import logging
import re
import hashlib
import secrets
import ssl
import time
from http import HTTPStatus
from pathlib import Path
from urllib.parse import urlsplit

from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed
from websockets.http11 import Response
from websockets.datastructures import Headers

class IgnoreEmptyConnections(logging.Filter):
    def filter(self, record):
        # Chrome may abandon an unused preconnected TCP socket.
        return not (record.exc_info and
                    isinstance(record.exc_info[1].__cause__, EOFError) and
                    str(record.exc_info[1].__cause__) == "connection closed while reading HTTP request line")


logging.getLogger("websockets.server").addFilter(IgnoreEmptyConnections())
WEB = Path(__file__).resolve().parents[1] / "web"
PAGES = {"/": "appointments.html", "/dashboard": "appointments.html",
         "/src/appointments.js": "src/appointments.js", "/src/appointments.css": "src/appointments.css", "/patient": "index.html", "/doctor": "index.html",
         "/src/app.js": "src/app.js", "/src/webrtc.js": "src/webrtc.js",
         "/src/style.css": "src/style.css"}
for item in ('review.js','holistic.js','tracking.js','skeleton.js','layout.json','gloss.js','protocol.js',
             'latency.js','captions.js','avatar.js','voice.js','chips.js','avatar/clips.json'):
    PAGES['/src/' + item] = 'src/' + item
for item in ('vision_bundle.mjs','holistic_landmarker.task','wasm/vision_wasm_internal.js',
             'wasm/vision_wasm_internal.wasm','wasm/vision_wasm_nosimd_internal.js',
             'wasm/vision_wasm_nosimd_internal.wasm'):
    PAGES['/vendor/' + item] = 'vendor/' + item
TYPES = {".json":"application/json", ".mjs":"text/javascript", ".task":"application/octet-stream",
         ".wasm":"application/wasm", ".html": "text/html", ".js": "text/javascript", ".css": "text/css"}
rooms = {}
dashboards = set()
doctor_key = secrets.token_hex(16)
booking_origin = None


def notify_doctor():
    waiting = [entry["answer"] for entry in rooms.values()
               if "answer" in entry and "patient" in entry["peers"]]
    if dashboards:
        from websockets.asyncio.server import broadcast
        broadcast(dashboards, json.dumps({"type": "queue", "waiting": waiting}))


async def dashboard(ws, key):
    if not isinstance(key, str) or not secrets.compare_digest(key.encode(), doctor_key.encode()):
        await send(ws, "error", message="Incorrect dashboard code.")
        return
    dashboards.add(ws)
    try:
        notify_doctor()
        await ws.wait_closed()
    finally:
        dashboards.discard(ws)


async def book(ws):
    if not booking_origin or len(rooms) >= 32:
        await send(ws, "error", message="Bookings unavailable. Try again later.")
        return
    invites = issue(booking_origin)
    patient, _ = invites["patient"]
    doctor, code = invites["doctor"]
    name = urlsplit(patient).query.removeprefix("room=")
    rooms[name]["answer"] = dict(room=name, url=doctor, code=code)
    await send(ws, "booked", url=patient)



def page(connection, request):
    path = urlsplit(request.path).path
    if request.path == "/signal":
        return None
    if 'Upgrade' in request.headers or path not in PAGES:
        return connection.respond(HTTPStatus.NOT_FOUND, "Unknown page")
    file = WEB / PAGES[path]
    if not file.is_file():
        if path.endswith("/clips.json"):
            # Not an error: the avatar falls back to a text-only gloss sequence until clips are built.
            return Response(204, "No Content", Headers({"Content-Length": "0", "Cache-Control": "no-store",
                                                        "Connection": "close"}), b"")
        return connection.respond(HTTPStatus.NOT_FOUND, "Run python setup_tracking.py")
    body = file.read_bytes()
    headers = Headers({"Content-Type": TYPES[file.suffix] + ("" if file.suffix in (".wasm",".task") else "; charset=utf-8"),
                       "Content-Length": str(len(body)), "Cache-Control": "no-store",
                       "Connection": "close", "Referrer-Policy": "no-referrer",
                       "Content-Security-Policy": "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; img-src 'self' data:; connect-src 'self' ws://localhost:* ws://127.0.0.1:*; media-src 'self' blob:; frame-ancestors 'none'"})
    return Response(200, "OK", headers, body)


async def send(ws, kind, **fields):
    await ws.send(json.dumps({"type": kind, **fields}))


async def signal(ws):
    try:
        join = json.loads(await asyncio.wait_for(ws.recv(), 15))
    except (ValueError, RecursionError, TimeoutError, ConnectionClosed):
        return
    if not isinstance(join, dict):
        return
    if join.get("type") == "book":
        return await book(ws)
    if join.get("type") == "dashboard":
        return await dashboard(ws, join.get("key"))
    if join.get("type") != "join":
        return
    name, role = join.get("room"), join.get("role")
    token, code = join.get("token"), join.get("code", "")
    entry = rooms.get(name) if isinstance(name, str) else None
    if (not entry or role not in ("patient", "doctor")
            or role not in entry["credentials"]
            or time.monotonic() >= entry["deadline"]
            or not isinstance(token, str) or not isinstance(code, str)
            or not secrets.compare_digest(entry["credentials"][role], digest(token, code))):
        await send(ws, "error", message="Invalid, used or expired invitation.")
        return

    # No await between the check and consumption of a seat.
    del entry["credentials"][role]
    del join, token, code
    room = entry["peers"]
    room[role] = ws
    if role == "doctor":
        entry.pop("answer", None)
    notify_doctor()
    other = "doctor" if role == "patient" else "patient"
    try:
        if other in room:
            # Always prepare the responder before asking the patient for an offer.
            await send(room["doctor"], "ready")
            await send(room["patient"], "ready")
        else:
            await send(ws, "waiting")
        async for raw in ws:
            packet = json.loads(raw)
            if not isinstance(packet, dict):
                continue
            allowed = ("ice-candidate", "offer" if role == "patient" else "answer")
            peer = room.get(other)
            if peer and packet.get("type") in allowed:
                kind = packet["type"]
                if kind == "ice-candidate":
                    candidate = packet.get("candidate")
                    if not isinstance(candidate, dict) or not isinstance(candidate.get("candidate"), str):
                        return
                    await send(peer, kind, candidate=candidate)
                else:
                    desc = packet.get("description")
                    if (not isinstance(desc, dict) or desc.get("type") != kind
                            or not isinstance(desc.get("sdp"), str)):
                        return
                    await send(peer, kind, description={"type": kind, "sdp": desc["sdp"]})
    except (ValueError, RecursionError, ConnectionClosed):
        pass
    finally:
        await retire(name, entry, ws)


def digest(token, code):
    return hashlib.sha256(json.dumps([token, code]).encode()).digest()


async def retire(name, entry, leaving=None):
    if rooms.get(name) is not entry:
        return
    del rooms[name]
    notify_doctor()
    entry["credentials"].clear()
    entry["timer"].cancel()
    peers = list(entry["peers"].values())
    entry["peers"].clear()
    await asyncio.gather(*(peer.close(1000, "Consultation ended")
                           for peer in peers if peer is not leaving))


def issue(origin, lifetime=3600):
    name = secrets.token_urlsafe(18)
    entry = rooms[name] = dict(credentials={}, peers={}, deadline=time.monotonic()+lifetime)
    entry["timer"] = asyncio.get_running_loop().call_later(
        lifetime, lambda: asyncio.create_task(retire(name, entry)))
    invitations = {}
    for role in ("patient", "doctor"):
        token = secrets.token_urlsafe(32)
        code = secrets.token_hex(8) if role == "doctor" else ""
        entry["credentials"][role] = digest(token, code)
        invitations[role] = (f"{origin}/{role}?room={name}#{token}", code)
    return invitations


async def main(args):
    global booking_origin
    tls = None
    if args.origin:
        if not re.fullmatch(r"https://[a-zA-Z0-9.-]+(:[0-9]+)?", args.origin):
            raise SystemExit("Use the exact HTTPS origin without a trailing slash")
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.minimum_version = ssl.TLSVersion.TLSv1_2
        tls.load_cert_chain(args.cert, args.key)
    origin = args.origin or f"http://127.0.0.1:{args.port}"
    host = "0.0.0.0" if tls else "127.0.0.1"
    async with serve(signal, host, args.port, process_request=page, origins=[origin],
                     ssl=tls, max_size=65536, compression=None):
        booking_origin = origin
        print("Book a consultation:", origin, flush=True)
        print("Doctor dashboard:", origin + "/dashboard", flush=True)
        print("Private doctor dashboard code:", doctor_key, flush=True)
        await asyncio.Future()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=5173)
    parser.add_argument("--origin")
    parser.add_argument("--cert")
    parser.add_argument("--key")
    args = parser.parse_args()
    if any((args.origin, args.cert, args.key)) and not all((args.origin, args.cert, args.key)):
        parser.error("Provide --origin, --cert and --key together")
    try:
        asyncio.run(main(args))
    except KeyboardInterrupt:
        pass
