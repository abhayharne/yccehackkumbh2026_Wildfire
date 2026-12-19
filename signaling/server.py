"""Local call page and two-party WebRTC signaling. No recordings or chat logs."""
import argparse
import asyncio
import json
import logging
import re
import socket
from http import HTTPStatus
from pathlib import Path
from urllib.parse import urlsplit

from websockets.asyncio.client import connect
from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed
from websockets.http11 import Response
from websockets.datastructures import Headers

try:
    from signaling import speech
except ImportError:  # Run as python signaling/server.py
    import speech

class IgnoreEmptyConnections(logging.Filter):
    def filter(self, record):
        # Chrome may abandon an unused preconnected TCP socket.
        return not (record.exc_info and
                    isinstance(record.exc_info[1].__cause__, EOFError) and
                    str(record.exc_info[1].__cause__) == "connection closed while reading HTTP request line")


logging.getLogger("websockets.server").addFilter(IgnoreEmptyConnections())
WEB = Path(__file__).resolve().parents[1] / "web"
PAGES = {"/": "index.html", "/patient": "index.html", "/doctor": "index.html",
         "/src/app.js": "src/app.js", "/src/webrtc.js": "src/webrtc.js",
         "/src/style.css": "src/style.css"}
for item in ('review.js','holistic.js','tracking.js','skeleton.js','layout.json','speech.js'):
    PAGES['/src/' + item] = 'src/' + item
for item in ('vision_bundle.mjs','holistic_landmarker.task','wasm/vision_wasm_internal.js',
             'wasm/vision_wasm_internal.wasm','wasm/vision_wasm_nosimd_internal.js',
             'wasm/vision_wasm_nosimd_internal.wasm','three.module.min.js'):
    PAGES['/vendor/' + item] = 'vendor/' + item
PAGES['/avatar'] = 'avatar.html'
for item in ('avatar.js','gloss.js','panel.js','page.js'):
    PAGES['/src/avatar/' + item] = 'src/avatar/' + item
# Sign library built by training/build_sign_library.py: one JSON file per gloss.
SIGN = re.compile(r'/avatar/signs/([A-Z0-9-]{1,48}|index)\.json')
TYPES = {".json":"application/json", ".mjs":"text/javascript", ".task":"application/octet-stream",
         ".wasm":"application/wasm", ".html": "text/html", ".js": "text/javascript", ".css": "text/css"}
rooms = {}


def page(connection, request, words=False, phrases=False):
    path = urlsplit(request.path).path
    if words and request.path == '/words':
        return None
    if path in ("/signal", "/transcribe"):
        return None
    sign = SIGN.fullmatch(path)
    if not sign and path not in PAGES:
        return connection.respond(HTTPStatus.NOT_FOUND, "Unknown page")
    file = WEB / ('avatar/signs/' + sign[1] + '.json' if sign else PAGES[path])
    if not file.is_file():
        return connection.respond(HTTPStatus.NOT_FOUND,
                                  "Run python -m training.build_sign_library" if sign else "Run python setup_tracking.py")
    body = file.read_bytes()
    if (words or phrases) and file.suffix=='.html':
        attrs = (b' data-words="true"' if words else b'') + (b' data-phrases="true"' if phrases else b'')
        body = body.replace(b'<body>', b'<body'+attrs+b'>', 1)
    # Binary types must not carry a charset, or Chrome refuses streaming WebAssembly compilation.
    text = file.suffix in (".html", ".js", ".mjs", ".css", ".json")
    headers = Headers({"Content-Type": TYPES[file.suffix] + ("; charset=utf-8" if text else ""),
                       "Content-Length": str(len(body)), "Cache-Control": "no-store",
                       "Connection": "close", "Referrer-Policy": "no-referrer",
                       "Content-Security-Policy": "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; img-src 'self' data:; connect-src 'self' ws://localhost:* ws://127.0.0.1:*; media-src 'self' blob:; frame-ancestors 'none'"})
    return Response(200, "OK", headers, body)


async def send(ws, kind, **fields):
    await ws.send(json.dumps({"type": kind, **fields}))


async def signal(ws):
    try:
        join = json.loads(await asyncio.wait_for(ws.recv(), 15))
    except (ValueError, TimeoutError, ConnectionClosed):
        return
    if not isinstance(join, dict) or join.get("type") != "join":
        return
    name, role = join.get("room"), join.get("role")
    if (role not in ("patient", "doctor") or not isinstance(name, str)
            or not re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", name)):
        await send(ws, "error", message="Invalid room or role.")
        return

    room = rooms.setdefault(name, {})
    if role in room:
        await send(ws, "error", message=f"The {role} seat is already taken.")
        return
    room[role] = ws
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
                await peer.send(json.dumps(packet))
    except (ValueError, ConnectionClosed):
        pass
    finally:
        del room[role]
        if not room:
            del rooms[name]
        else:
            try:
                await send(room[other], "left")
            except ConnectionClosed:
                pass


async def bridge(local, upstream):
    """Keep browser permissions on localhost while forwarding only signaling."""
    async def copy(source, destination):
        async for packet in source:
            await destination.send(packet)

    try:
        async with connect(upstream, open_timeout=5, compression=None) as remote:
            tasks = [asyncio.create_task(copy(local, remote)),
                     asyncio.create_task(copy(remote, local))]
            try:
                await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
    except (OSError, TimeoutError, ConnectionClosed):
        await send(local, "error", message="Cannot reach the host. Check its IP and Wi-Fi.")


async def main(args, word_handler=None, bound_socket=None):
    host = "0.0.0.0" if args.lan else "127.0.0.1"
    port = bound_socket.getsockname()[1] if bound_socket is not None else args.port
    address = dict(sock=bound_socket) if bound_socket is not None else dict(host=host,port=port)
    origins = [f"http://{h}:{port}" for h in ("localhost", "127.0.0.1")]
    if args.lan:
        origins.append(None)  # Second laptop's Python relay has no browser Origin.

    async def handle(ws):
        if word_handler and ws.request.path == '/words':
            return await word_handler(ws)
        if ws.request.path == '/transcribe':
            # Speech stays on this laptop, even when signaling is bridged to another one.
            # Only this laptop's own browser pages (which send an Origin) may use it.
            if ws.request.headers.get('Origin') is None:
                return await ws.close(1008, 'Browser pages only')
            return await speech.handle(ws)
        if args.connect:
            await bridge(ws, f"ws://{args.connect}/signal")
        else:
            await signal(ws)

    def serve_page(connection, request):
        return page(connection,request,words=word_handler is not None,
                    phrases=getattr(args,'phrases',False))

    async with serve(handle, **address, process_request=serve_page, origins=origins,
                     max_size=65536, compression=None):
        if args.lan:
            print("Private LAN demo only. Other laptop runs one of these commands:")
            for ip in set(socket.gethostbyname_ex(socket.gethostname())[2]):
                if not ip.startswith("127."):
                    print(f"python signaling/server.py --connect {ip}:{port}")
        for role in ("patient", "doctor"):
            url = f"http://127.0.0.1:{port}/{role}?room=demo"
            print(url, flush=True)
            if word_handler and getattr(args,'open_tabs',False):
                import webbrowser
                webbrowser.open_new_tab(url)
        await asyncio.Future()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=5173)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--lan", action="store_true", help="Host on a trusted private network")
    mode.add_argument("--connect", metavar="HOST:PORT", help="Use another laptop's signaling server")
    try:
        asyncio.run(main(parser.parse_args()))
    except KeyboardInterrupt:
        pass
