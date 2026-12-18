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
        server.booking_origin = self.origin
        self.addCleanup(setattr, server, "booking_origin", None)

    async def receive(self, ws):
        return json.loads(await asyncio.wait_for(ws.recv(), 2))

    async def request(self, **packet):
        ws = await connect(self.url, origin=self.origin)
        self.addAsyncCleanup(ws.close)
        await ws.send(json.dumps(packet))
        return ws, await self.receive(ws)

    async def dashboard(self):
        desk, state = await self.request(type="dashboard", key=server.doctor_key)
        self.assertEqual(state, {"type": "queue", "waiting": []})
        return desk

    async def book(self, desk):
        patient, state = await self.request(type="book")
        # No patient URL, room number, token or code is sent to the client.
        self.assertEqual(state, {"type": "waiting"})
        answer, = (await self.receive(desk))["waiting"]
        parts = urlsplit(answer["url"])
        self.assertEqual(parts.path, "/doctor")
        self.assertEqual(parts.query, "room=" + answer["room"])
        return patient, dict(type="join", room=answer["room"], role="doctor",
                             token=parts.fragment, code=answer["code"])

    async def test_only_the_dashboard_gets_an_invitation(self):
        patient, state = await self.request(type="book")
        self.assertEqual(state, {"type": "waiting"})
        _, denied = await self.request(type="dashboard", key="wrong")
        self.assertEqual(denied["type"], "error")
        desk, state = await self.request(type="dashboard", key=server.doctor_key)
        self.assertEqual(len(state["waiting"]), 1)
        await patient.close()
        self.assertEqual((await self.receive(desk))["waiting"], [])

    async def test_doctor_requires_code_and_cannot_claim_patient_seat(self):
        desk = await self.dashboard()
        patient, answer = await self.book(desk)
        for invalid in [dict(code=""), dict(code=None), dict(code="wrong"),
                        dict(role="patient"), dict(token="wrong"), dict(room="demo")]:
            self.assertEqual((await self.request(**(answer | invalid)))[1]["type"], "error")
        doctor, state = await self.request(**answer)
        self.assertEqual(state["type"], "ready")
        self.assertEqual((await self.receive(patient))["type"], "ready")
        self.assertEqual((await self.receive(desk))["waiting"], [])
        self.assertEqual((await self.request(**answer))[1]["type"], "error")

    async def test_origin(self):
        with self.assertRaises(InvalidStatus):
            await connect(self.url, origin="https://invalid.example")

    async def test_lifecycle(self):
        desk = await self.dashboard()
        patient, answer = await self.book(desk)
        doctor, state = await self.request(**answer)
        self.assertEqual(state["type"], "ready")
        self.assertEqual((await self.receive(patient))["type"], "ready")
        self.assertEqual((await self.receive(desk))["waiting"], [])
        await patient.send('{"type":"chat","text":"discard"}')
        await patient.send('{"type":"offer","description":{"type":"offer","sdp":"test"}}')
        self.assertEqual((await self.receive(doctor))["type"], "offer")
        await doctor.close()
        await asyncio.wait_for(patient.wait_closed(), 2)
        self.assertEqual((await self.receive(desk))["waiting"], [])
        self.assertEqual((await self.request(**answer))[1]["type"], "error")
        _, second = await self.book(desk)
        self.assertNotEqual(answer["room"], second["room"])
        self.assertNotEqual(answer["token"], second["token"])

    async def test_timeout(self):
        self.addCleanup(setattr, server, "CALL_LIFETIME", server.CALL_LIFETIME)
        server.CALL_LIFETIME = 0.3
        desk = await self.dashboard()
        patient, answer = await self.book(desk)
        await asyncio.wait_for(patient.wait_closed(), 2)
        self.assertEqual((await self.receive(desk))["waiting"], [])
        self.assertEqual((await self.request(**answer))[1]["type"], "error")


if __name__ == "__main__":
    unittest.main()
