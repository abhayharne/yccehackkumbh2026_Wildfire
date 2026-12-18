"""Launch the local two-view demonstration as a separate process."""
import argparse
import asyncio
from http import HTTPStatus
from pathlib import Path
from urllib.parse import urlsplit

from signaling import server

DEMO = Path(__file__).resolve().parent / "demo"
HOST = "127.0.0.1"
ASSETS = {
    "/": "index.html",
    "/demo.js": "demo.js",
    "/demo.css": "demo.css",
    "/src/test-input.js": "test-input.js",
}


def replace_once(text, before, after):
    # Fail closed if the consultation pages change under the demo.
    if text.count(before) != 1:
        raise RuntimeError(f"Update the demo adapter for {before!r}")
    return text.replace(before, after, 1)


def demo_assets():
    """Prepare demo-only copies in memory. The live server files stay unchanged."""
    assets = {url: (DEMO / name).read_text(encoding="utf8") for url, name in ASSETS.items()}

    def source(path):
        return (server.WEB / server.PAGES[path]).read_text(encoding="utf8")

    html = source("/patient").replace('<body>', '<body data-panel="video">')
    html = html.replace('<video id="remote"', '<video muted id="remote"')
    html = html.replace("Your camera and microphone will turn on.", "Synthetic video only")
    html = html.replace('id="flashAlert" checked', 'id="flashAlert"')
    assets["/patient"] = assets["/doctor"] = html
    assets["/dashboard"] = source("/dashboard").replace(
        "Answer to start your camera and microphone.", "Answer to start the test video.")
    assets["/src/style.css"] = source("/src/style.css") + "\n" + (DEMO / "frame.css").read_text(encoding="utf8")

    # Adapt only the media inputs. Signaling, peer connections, data channels,
    # caption handling and latency calculations run through the real client.
    app = replace_once(source("/src/app.js"), "navigator.mediaDevices.getUserMedia(",
                       "demoStream(role, ")
    assets["/src/app.js"] = "import {demoStream} from './test-input.js';\n" + app
    tracking = source("/src/tracking.js")
    start = tracking.index("      const detector=await openDetector();")
    end = tracking.index("      updateButton();", start)
    tracking = tracking[:start] + "      cancel=sampleMovement(frameReady);\n" + tracking[end:]
    start = tracking.index("  function connectLocal() {")
    end = tracking.index("  function frameReady", start)
    tracking = tracking[:start] + "  function connectLocal() {}\n" + tracking[end:]
    tracking = tracking.replace("Tracking shares body, hand and face points. Skeleton only keeps your camera on locally.",
                                "Sample hand and body points. Skeleton only pauses the outgoing video.")
    tracking = tracking.replace("The patient can share movement with or without camera video.",
                                "Sample movement received through the keypoint channel.")
    assets["/src/tracking.js"] = "import {sampleMovement} from './test-input.js';\n" + tracking
    return {url: text.encode("utf8") for url, text in assets.items()}


def demo_handler(origin):
    assets = demo_assets()
    host = urlsplit(origin).netloc

    def page(connection, request):
        if request.headers.get_all("Host") != [host]:
            return connection.respond(HTTPStatus.FORBIDDEN, "Local demo only")
        path = urlsplit(request.path).path
        if request.path == "/signal":
            return None
        if "Upgrade" in request.headers:
            return connection.respond(HTTPStatus.NOT_FOUND, "Unknown page")

        if path == "/demo-session":
            # Generated in this demo process only. Never access the real server.
            if request.headers.get_all("X-Demo") != ["local"]:
                return connection.respond(HTTPStatus.FORBIDDEN, "Demo only")
            body = server.doctor_key.encode()
            mime = "text/plain"
        elif path in assets:
            body = assets[path]
            mime = server.TYPES[Path(ASSETS.get(path, server.PAGES.get(path))).suffix]
        elif path == "/src/avatar/clips.json":
            # Never serve locally recorded motion in the sample.
            return server.Response(204, "No Content", server.Headers({
                "Content-Length": "0", "Cache-Control": "no-store", "Connection": "close"}), b"")
        elif path.startswith("/src/"):
            return server.page(connection, request)
        else:
            return connection.respond(HTTPStatus.NOT_FOUND, "Unknown demo page")

        ancestors = "'self'" if path in ("/patient", "/doctor", "/dashboard") else "'none'"
        policy = ("default-src 'self'; script-src 'self'; media-src 'self' blob:; "
                  f"connect-src 'self' ws://{host}; frame-ancestors {ancestors}; "
                  "object-src 'none'; base-uri 'none'")
        headers = server.Headers({
            "Content-Type": mime + "; charset=utf-8",
            "Content-Length": str(len(body)),
            "Cache-Control": "no-store",
            "Connection": "close",
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
            "Permissions-Policy": "camera=(), microphone=()",
            "Content-Security-Policy": policy,
        })
        return server.Response(200, "OK", headers, body)
    return page


async def main(port):
    origin = f"http://{HOST}:{port}"
    server.booking_origin = origin
    async with server.serve(server.signal, HOST, port, origins=[origin],
                            process_request=demo_handler(origin), max_size=65536, compression=None):
        print("Open the local demo at", origin, flush=True)
        await asyncio.Future()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=5198)
    try:
        asyncio.run(main(parser.parse_args().port))
    except KeyboardInterrupt:
        pass
