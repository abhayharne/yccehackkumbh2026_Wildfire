import asyncio
import json
import sys
import unittest
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from signaling import server
from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus


class Security(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.origin = "http://127.0.0.1"
        listener = await server.serve(server.signal, "127.0.0.1", 0,
                                      origins=[self.origin], process_request=server.page)
        self.addAsyncCleanup(listener.wait_closed)
        self.addCleanup(listener.close)
        self.url = f"ws://127.0.0.1:{listener.sockets[0].getsockname()[1]}/signal"
        self.invites = server.issue(self.origin)

    async def join(self, role, **changes):
        url, code = self.invites[role]
        parts = urlsplit(url)
        packet = dict(type="join", room=parts.query[5:], role=role, token=parts.fragment)
        if code:
            packet["code"] = code
        ws = await connect(self.url, origin=self.origin)
        self.addAsyncCleanup(ws.close)
        await ws.send(json.dumps(packet | changes))
        return ws, json.loads(await asyncio.wait_for(ws.recv(), 2))["type"]

    async def test_doctor_requires_code(self):
        self.assertEqual(self.invites["patient"][1], "")
        for code in ("", None, "wrong"):
            self.assertEqual((await self.join("doctor", code=code))[1], "error")
        self.assertEqual((await self.join("doctor"))[1], "waiting")
        self.assertEqual((await self.join("patient"))[1], "ready")

    async def test_appointment(self):
        server.booking_origin = self.origin
        self.addCleanup(setattr, server, "booking_origin", None)
        async with connect(self.url, origin=self.origin) as bad:
            await bad.send(json.dumps(dict(type="dashboard", key="invalid")))
            self.assertEqual(json.loads(await bad.recv())["type"], "error")
        async with connect(self.url, origin=self.origin) as desk:
            await desk.send(json.dumps(dict(type="dashboard", key=server.doctor_key)))
            self.assertEqual(json.loads(await desk.recv())["waiting"], [])
            async with connect(self.url, origin=self.origin) as book:
                await book.send('{"type":"book"}')
                result = json.loads(await book.recv())
                self.assertEqual(set(result), {"type", "url"})
                self.invites["patient"] = (result["url"], "")
            patient, state = await self.join("patient")
            self.assertEqual(state, "waiting")
            answer, = json.loads(await asyncio.wait_for(desk.recv(), 2))["waiting"]
            self.invites["doctor"] = answer["url"], answer["code"]
            self.assertEqual((await self.join("doctor"))[1], "ready")
            self.assertEqual(json.loads(await patient.recv())["type"], "ready")
            self.assertEqual(json.loads(await desk.recv())["waiting"], [])

    async def test_origin(self):
        with self.assertRaises(InvalidStatus):
            await connect(self.url, origin="https://invalid.example")

    async def test_lifecycle(self):
        for bad in [dict(room="demo"), dict(token=""), dict(code="bad"), dict(token=self.invites["doctor"][0].split("#")[1])]:
            self.assertEqual((await self.join("patient", **bad))[1], "error")
        patient, state = await self.join("patient")
        self.assertEqual(state, "waiting")
        self.assertEqual((await self.join("patient"))[1], "error")
        doctor, state = await self.join("doctor")
        self.assertEqual(state, "ready")
        self.assertEqual(json.loads(await patient.recv())["type"], "ready")
        await patient.send('{"type":"chat","text":"discard"}')
        await patient.send('{"type":"offer","description":{"type":"offer","sdp":"test"}}')
        self.assertEqual(json.loads(await asyncio.wait_for(doctor.recv(), 2))["type"], "offer")
        await doctor.close()
        await asyncio.wait_for(patient.wait_closed(), 2)
        self.assertEqual((await self.join("doctor"))[1], "error")
        self.assertEqual((await self.join("patient"))[1], "error")
        self.assertNotEqual(server.issue(self.origin)["patient"], self.invites["patient"])

    async def test_timeout(self):
        self.invites = server.issue(self.origin, lifetime=0.2)
        ws, state = await self.join("doctor")
        self.assertEqual(state, "waiting")
        await asyncio.wait_for(ws.wait_closed(), 2)
        self.assertEqual((await self.join("patient"))[1], "error")


if __name__ == "__main__":
    unittest.main()
