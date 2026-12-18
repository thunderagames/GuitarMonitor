import http.client
import json
import socket
import time
import unittest

from guitar_core.config import default_config
from guitar_server.server import MonitorServer


def free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = int(sock.getsockname()[1])
    sock.close()
    return port


def http_post(port: int, path: str, payload: dict | None = None) -> tuple[int, dict]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    body = None if payload is None else json.dumps(payload)
    headers = {"Content-Type": "application/json"} if body is not None else {}
    conn.request("POST", path, body=body, headers=headers)
    response = conn.getresponse()
    data = json.loads(response.read().decode())
    conn.close()
    return response.status, data


def http_get(port: int, path: str) -> tuple[int, str | None, bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request("GET", path)
    response = conn.getresponse()
    body = response.read()
    content_type = response.getheader("Content-Type")
    conn.close()
    return response.status, content_type, body


def tcp_note(tcp_port: int, http_port: int, midi: int, timeout: float = 8.0) -> dict | None:
    conn = socket.create_connection(("127.0.0.1", tcp_port), timeout=2)
    conn.settimeout(timeout)
    buffer = b""
    found = None
    start = time.time()
    try:
        status, _ = http_post(http_port, "/api/simulate", {"midi": midi, "velocity": 0.8, "duration": 0.9})
        assert status == 200
        while time.time() - start < timeout:
            try:
                chunk = conn.recv(65536)
            except socket.timeout:
                continue
            if not chunk:
                break
            buffer += chunk
            while b"\n" in buffer:
                line, buffer = buffer.split(b"\n", 1)
                if not line.strip():
                    continue
                try:
                    message = json.loads(line)
                except Exception:
                    continue
                for event in message.get("events", []):
                    if event.get("type") == "note_on" and event.get("midi") == midi:
                        found = event
                        break
                if found:
                    break
            if found:
                break
    finally:
        conn.close()
    return found


class ServerTests(unittest.TestCase):
    def test_static_api_and_config(self):
        server = MonitorServer(
            default_config("line_in"),
            host="127.0.0.1",
            port=0,
            tcp_port=0,
            source="simulate",
            start=True,
        )
        server.start()
        port = server.actual_port
        try:
            status, _, body = http_get(port, "/api/health")
            self.assertEqual(status, 200)
            health = json.loads(body)
            self.assertTrue(health["ok"])
            self.assertTrue(health["running"])
            self.assertEqual(health["source"], "simulate")

            status, _, body = http_get(port, "/")
            self.assertEqual(status, 200)
            self.assertIn(b"GuitarScope", body)
            self.assertIn(b"waveform", body)

            status, _, body = http_get(port, "/app.js")
            self.assertEqual(status, 200)
            self.assertIn(b"EventSource", body)

            status, _, body = http_get(port, "/styles.css")
            self.assertEqual(status, 200)
            self.assertIn(b".piano", body)

            status, data = http_post(port, "/api/config", {"input": {"preset": "instrument_usb"}})
            self.assertEqual(status, 200)
            self.assertEqual(data["config"]["input"]["preset"], "instrument_usb")
            self.assertAlmostEqual(data["config"]["input"]["gain_db"], 6.0)
            self.assertAlmostEqual(data["config"]["input"]["highpass_hz"], 45.0)

            status, data = http_post(port, "/api/stop")
            self.assertEqual(status, 200)
            self.assertFalse(data["runtime"]["running"])

            status, data = http_post(port, "/api/start")
            self.assertEqual(status, 200)
            self.assertTrue(data["runtime"]["running"])
        finally:
            server.stop()

    def test_simulate_tcp_note(self):
        tcp_port = free_port()
        server = MonitorServer(
            default_config("manual"),
            host="127.0.0.1",
            port=0,
            tcp_port=tcp_port,
            source="simulate",
            start=True,
        )
        server.start()
        port = server.actual_port
        # Dar tiempo a la rutina de simulación a calibrar su silencio inicial.
        time.sleep(1.3)
        try:
            event = tcp_note(tcp_port, port, 60, timeout=8)
            self.assertIsNotNone(event)
            self.assertEqual(event["midi"], 60)
            self.assertEqual(event["name"], "Do4")
            self.assertEqual(event["schema"], 1)
            self.assertGreater(event["confidence"], 0.3)
        finally:
            server.stop()


if __name__ == "__main__":
    unittest.main()