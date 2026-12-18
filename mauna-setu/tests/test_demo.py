"""Smoke checks for the separate loopback demo and the real call UI."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from demo_server import demo_handler
from signaling import server


class DemoTests(unittest.TestCase):
    def setUp(self):
        self.host = "127.0.0.1:5198"
        self.page = demo_handler("http://" + self.host)

    def fetch(self, path, **headers):
        headers.setdefault("Host", self.host)
        request = SimpleNamespace(path=path, headers=server.Headers(headers))
        connection = SimpleNamespace(respond=lambda status, msg: SimpleNamespace(status_code=status))
        return self.page(connection, request)

    def test_local_demo(self):
        self.assertEqual(self.fetch("/", Host="example.org").status_code, 403)
        self.assertEqual(self.fetch("/demo-session").status_code, 403)
        self.assertEqual(self.fetch("/demo-session", **{"X-Demo": "local"}).status_code, 200)
        for url in ("/", "/demo.js", "/patient", "/doctor", "/dashboard"):
            response = self.fetch(url)
            self.assertEqual(response.status_code, 200)
            self.assertNotIn(server.doctor_key.encode(), response.body)
            self.assertEqual(response.headers["Permissions-Policy"], "camera=(), microphone=()")

    def test_demo_inputs(self):
        self.assertIn(b"await demoStream(role", self.fetch("/src/app.js").body)
        tracking = self.fetch("/src/tracking.js").body
        self.assertIn(b"sampleMovement(frameReady)", tracking)
        self.assertNotIn(b"127.0.0.1:8000", tracking)
        self.assertEqual(self.fetch("/src/avatar/clips.json").status_code, 204)

    def test_real_app_is_unchanged(self):
        self.assertNotIn("/demo-session", server.PAGES)
        self.assertNotIn("/src/test-input.js", server.PAGES)
        request = SimpleNamespace(path="/", headers=server.Headers())
        live = server.page(None, request)
        self.assertIn("frame-ancestors 'none'", live.headers["Content-Security-Policy"])
        self.assertNotIn(b"<iframe", live.body)
        request.path = "/src/app.js"
        self.assertIn(b"await navigator.mediaDevices.getUserMedia(", server.page(None, request).body)


if __name__ == "__main__":
    unittest.main()
