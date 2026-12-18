"""Servidor local: HTTP/SSE para el visor y TCP para motores externos."""

from __future__ import annotations

import json
import queue
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
import socketserver

from guitar_core import __version__
from guitar_core.bus import EventBus
from guitar_core.config import AppConfig, apply_preset, default_config, validated
from guitar_core.engine import GuitarEngine
from guitar_core.live import SoundDeviceSource, list_input_devices
from guitar_core.scales import interval_for_note
from guitar_core.simulator import Simulator

WEB_DIR = Path(__file__).resolve().parents[1] / "web"


class Client:
    """Colas de un cliente SSE/TCP. La cola maxsize=1 descarta estado viejo."""

    def __init__(self) -> None:
        self._queue: queue.Queue[dict] = queue.Queue(maxsize=128)

    def publish(self, message: dict) -> None:
        has_events = bool(message.get("events"))
        if has_events:
            # No descartar mensajes con eventos: el juego necesita los note_on/off.
            # Si la cola está llena, quitar el estado más antiguo sin eventos.
            try:
                self._queue.put_nowait(message)
                return
            except queue.Full:
                pass
            dropped_state = False
            while not self._queue.empty():
                try:
                    old = self._queue.get_nowait()
                except queue.Empty:
                    break
                if not old.get("events"):
                    self._queue.put_nowait(message)
                    dropped_state = True
                    break
            if not dropped_state:
                try:
                    self._queue.get_nowait()
                except queue.Empty:
                    pass
                try:
                    self._queue.put_nowait(message)
                except queue.Full:
                    pass
        else:
            try:
                self._queue.put_nowait(message)
            except queue.Full:
                try:
                    self._queue.get_nowait()
                except queue.Empty:
                    pass
                try:
                    self._queue.put_nowait(message)
                except queue.Full:
                    pass

    def get(self, timeout: float | None = None) -> dict:
        return self._queue.get(timeout=timeout)


def _json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


class MonitorHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, context: "MonitorServer"):
        super().__init__(address, MonitorHTTPHandler)
        self.context = context


class MonitorTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, context: "MonitorServer"):
        super().__init__(address, MonitorTCPHandler)
        self.context = context


class MonitorHTTPHandler(BaseHTTPRequestHandler):
    server_version = "GuitarScope/0.1"
    protocol_version = "HTTP/1.1"

    @property
    def context(self) -> "MonitorServer":
        return self.server.context  # type: ignore[attr-defined]

    def log_message(self, fmt: str, *args: Any) -> None:
        # Log mínimo; el servidor también informa por stderr al inicio.
        return

    def _cors(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")

    def _send_bytes(self, body: bytes, content_type: str, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self._cors()
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _send_json(self, value: Any, status: int = 200) -> None:
        self._send_bytes(_json_bytes(value), "application/json; charset=utf-8", status)

    def _send_error_json(self, message: str, status: int = 400) -> None:
        self._send_json({"ok": False, "error": message}, status)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        if not raw:
            return {}
        value = json.loads(raw.decode("utf-8"))
        if not isinstance(value, dict):
            raise ValueError("El cuerpo debe ser un objeto JSON")
        return value

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self._cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]
        try:
            if path == "/api/health":
                self._send_json({"ok": True, "version": __version__, **self.context.runtime()})
            elif path == "/api/config":
                self._send_json(
                    {
                        "ok": True,
                        "config": self.context.engine.config.to_dict(),
                        "runtime": self.context.runtime(),
                    }
                )
            elif path == "/api/state":
                self._send_json({"ok": True, **self.context.engine.snapshot()})
            elif path == "/api/devices":
                self._send_json({"ok": True, **list_input_devices()})
            elif path == "/api/scales":
                from guitar_core.scales import SCALES

                self._send_json(
                    {
                        "ok": True,
                        "scales": [
                            {"id": key, "name": value["name"], "semitones": list(value["semitones"])}
                            for key, value in SCALES.items()
                        ],
                    }
                )
            elif path == "/api/stream":
                self._stream()
            elif path in ("/", "/index.html"):
                self._serve_file(WEB_DIR / "index.html", "text/html; charset=utf-8")
            elif path in ("/game", "/game.html"):
                self._serve_file(WEB_DIR / "game.html", "text/html; charset=utf-8")
            elif path == "/app.js":
                self._serve_file(WEB_DIR / "app.js", "text/javascript; charset=utf-8")
            elif path == "/game.js":
                self._serve_file(WEB_DIR / "game.js", "text/javascript; charset=utf-8")
            elif path == "/game.css":
                self._serve_file(WEB_DIR / "game.css", "text/css; charset=utf-8")
            elif path == "/styles.css":
                self._serve_file(WEB_DIR / "styles.css", "text/css; charset=utf-8")
            elif path == "/vendor/phaser.min.js":
                self._serve_file(
                    WEB_DIR / "vendor" / "phaser.min.js",
                    "application/javascript; charset=utf-8",
                )
            else:
                self._send_error_json("Ruta no encontrada", 404)
        except ValueError as exc:
            self._send_error_json(str(exc), 400)
        except Exception as exc:
            self._send_error_json(f"Error interno: {exc}", 500)

    def do_POST(self) -> None:
        path = self.path.split("?", 1)[0]
        try:
            if path == "/api/config":
                updates = self._read_json()
                ok, payload = self.context.apply_config(updates)
                if ok:
                    self._send_json(payload)
                else:
                    self._send_error_json(str(payload), 400)
            elif path == "/api/start":
                ok, error = self.context.start_running()
                if ok:
                    self._send_json(
                        {
                            "ok": True,
                            "runtime": self.context.runtime(),
                            "state": self.context.engine.snapshot(),
                        }
                    )
                else:
                    self._send_error_json(str(error), 400)
            elif path == "/api/stop":
                self.context.stop_running()
                self._send_json({"ok": True, "runtime": self.context.runtime()})
            elif path == "/api/calibrate":
                result = self.context.engine.calibrate()
                self._send_json({"ok": True, **result, "state": self.context.engine.snapshot()})
            elif path == "/api/simulate":
                data = self._read_json()
                if self.context.source != "simulate":
                    self._send_error_json(
                        "El simulador solo está activo en modo simulación", 400
                    )
                    return
                midi = int(data.get("midi", 60))
                velocity = float(data.get("velocity", 0.8))
                duration = float(data.get("duration", 0.9))
                if not 0 <= midi <= 127:
                    self._send_error_json("La nota MIDI debe estar entre 0 y 127", 400)
                    return
                if not 0.05 <= duration <= 10.0:
                    self._send_error_json("La duración debe estar entre 0.05 y 10 s", 400)
                    return
                if self.context.simulator is None:
                    self._send_error_json("El simulador no está disponible", 400)
                    return
                self.context.simulator.note(midi, velocity, duration)
                self._send_json({"ok": True})
            elif path == "/api/game/interval":
                data = self._read_json()
                try:
                    result = interval_for_note(
                        data.get("scale"),
                        data.get("root"),
                        data.get("midi"),
                    )
                except ValueError as exc:
                    self._send_error_json(str(exc), 400)
                    return
                self._send_json({"ok": True, **result})
            else:
                self._send_error_json("Ruta no encontrada", 404)
        except ValueError as exc:
            self._send_error_json(str(exc), 400)
        except Exception as exc:
            self._send_error_json(f"Error interno: {exc}", 500)

    def _serve_file(self, path: Path, content_type: str) -> None:
        try:
            body = path.read_bytes()
        except OSError:
            self._send_error_json("Archivo de interfaz no encontrado", 404)
            return
        self._send_bytes(body, content_type)

    def _stream(self) -> None:
        context = self.context
        client = Client()
        context._add_client(client)
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.send_header("X-Accel-Buffering", "no")
            self.send_header("Transfer-Encoding", "chunked")
            self._cors()
            self.end_headers()

            def send_sse(value: dict) -> None:
                payload = b"data: " + _json_bytes(value) + b"\n\n"
                self.wfile.write(f"{len(payload):X}\r\n".encode("ascii") + payload + b"\r\n")
                self.wfile.flush()

            def send_chunk(payload: bytes) -> None:
                self.wfile.write(f"{len(payload):X}\r\n".encode("ascii") + payload + b"\r\n")
                self.wfile.flush()

            send_chunk(b"retry: 1000\n\n")
            send_sse(context.engine.snapshot())
            while not context._stop_event.is_set():
                try:
                    message = client.get(timeout=15)
                except queue.Empty:
                    send_chunk(b": ping\n\n")
                    continue
                send_sse(message)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            try:
                self.wfile.write(b"0\r\n\r\n")
                self.wfile.flush()
            except OSError:
                pass
            self.close_connection = True
            context._remove_client(client)


class MonitorTCPHandler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        context = self.server.context  # type: ignore[attr-defined]
        client = Client()
        context._add_client(client)
        try:
            self._send_line(context.engine.snapshot())
            while not context._stop_event.is_set():
                try:
                    message = client.get(timeout=15)
                except queue.Empty:
                    continue
                self._send_line(message)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            context._remove_client(client)

    def _send_line(self, message: dict) -> None:
        self.wfile.write(_json_bytes(message) + b"\n")
        self.wfile.flush()


class MonitorServer:
    def __init__(
        self,
        config: AppConfig | None = None,
        *,
        host: str = "127.0.0.1",
        port: int = 8765,
        tcp_port: int = 8766,
        source: str = "audio",
        start: bool = True,
    ):
        self.config = validated(config or default_config("line_in"))
        self.host = host
        self.port = port
        self.tcp_port = tcp_port
        self.source = "simulate" if source == "simulate" else "audio"
        self.bus = EventBus()
        self.engine = GuitarEngine(self.config, bus=self.bus)
        self._lock = threading.RLock()
        self._running = False
        self._error: str | None = None
        self._stop_event = threading.Event()
        self._source_thread: threading.Thread | None = None
        self._source_obj: SoundDeviceSource | None = None
        self._simulator: Simulator | None = None
        self._clients: set[Client] = set()
        self._clients_lock = threading.Lock()
        self._httpd: MonitorHTTPServer | None = None
        self._tcpd: MonitorTCPServer | None = None
        self._http_thread: threading.Thread | None = None
        self._tcp_thread: threading.Thread | None = None
        self._tcp_error: str | None = None
        self._start = start

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> None:
        with self._lock:
            if self._httpd is not None:
                return
            self._httpd = MonitorHTTPServer((self.host, self.port), self)
            self._http_thread = threading.Thread(
                target=self._httpd.serve_forever, name="guitar-http", daemon=True
            )
            self._http_thread.start()

            self._tcpd = None
            if self.tcp_port:
                try:
                    self._tcpd = MonitorTCPServer((self.host, self.tcp_port), self)
                    self._tcp_thread = threading.Thread(
                        target=self._tcpd.serve_forever,
                        name="guitar-tcp",
                        daemon=True,
                    )
                    self._tcp_thread.start()
                except OSError as exc:
                    self._tcp_error = str(exc)

            if self._start:
                ok, error = self._start_runner_locked()
                self._running = ok
                if not ok:
                    self._error = error

    def stop(self) -> None:
        with self._lock:
            self._running = False
            self._stop_runner_locked()
            if self._httpd is not None:
                self._httpd.shutdown()
                self._httpd.server_close()
                self._httpd = None
            if self._tcpd is not None:
                self._tcpd.shutdown()
                self._tcpd.server_close()
                self._tcpd = None

    def start_running(self) -> tuple[bool, str | None]:
        with self._lock:
            if self._running:
                return True, None
            try:
                self._start_runner_locked()
                self._running = True
                self._error = None
                return True, None
            except Exception as exc:
                self._error = str(exc)
                return False, str(exc)

    def stop_running(self) -> None:
        with self._lock:
            self._running = False
            self._stop_runner_locked()
            self._error = None

    def _start_runner_locked(self) -> tuple[bool, str | None]:
        self._stop_event.clear()
        source = None
        try:
            if self.source == "simulate":
                self.engine.start(
                    source_name="simulate",
                    metadata={"device": "simulador", "kind": "synthetic"},
                )
                self._simulator = Simulator(
                    self.engine,
                    self.engine.config.input.samplerate,
                    self.engine.config.input.blocksize,
                )
                self._simulator.start()
                self._source_obj = None
                self._source_thread = None
            else:
                cfg = self.engine.config.input
                source = SoundDeviceSource(
                    cfg.device,
                    cfg.samplerate,
                    cfg.blocksize,
                    channel=cfg.channel,
                    mix_channels=cfg.mix_channels,
                )
                self._source_obj = source
                self.engine.start(
                    source_name="audio",
                    metadata=source.describe(),
                )
                self._source_thread = threading.Thread(
                    target=self._audio_loop,
                    args=(source,),
                    name="guitar-audio",
                    daemon=True,
                )
                self._source_thread.start()
            return True, None
        except Exception as exc:
            if source is not None:
                try:
                    source.close()
                except Exception:
                    pass
            if self._source_obj is source:
                self._source_obj = None
            self._simulator = None
            self._source_thread = None
            return False, str(exc)

    def _stop_runner_locked(self) -> None:
        self._stop_event.set()
        if self._source_thread is not None:
            self._source_thread.join(timeout=1.5)
        if self._simulator is not None:
            self._simulator.stop(timeout=1.0)
        if self._source_obj is not None:
            self._source_obj.close()
        self._source_thread = None
        self._simulator = None
        self._source_obj = None
        try:
            self.engine.stop()
        except Exception:
            pass

    def _audio_loop(self, source: SoundDeviceSource) -> None:
        try:
            while not self._stop_event.is_set():
                block = source.read(self.engine.config.input.blocksize)
                if block is None:
                    break
                self.engine.feed(block)
        except Exception as exc:
            if not self._stop_event.is_set():
                self._error = f"Error de entrada de audio: {exc}"
                self._running = False
                try:
                    self.engine.stop()
                except Exception:
                    pass
        finally:
            if not self._stop_event.is_set():
                self._running = False

    # ------------------------------------------------------------------ config
    def apply_config(self, updates: dict[str, Any]) -> tuple[bool, dict[str, Any] | str]:
        with self._lock:
            updates = dict(updates or {})
            new_source = str(updates.get("source", self.source))
            if new_source not in ("audio", "simulate"):
                return False, "El origen debe ser 'audio' o 'simulate'"

            current = self.engine.config
            input_updates = dict(updates.get("input") or {})
            if (
                "preset" in input_updates
                and str(input_updates["preset"]) != current.input.preset
            ):
                current = apply_preset(current, str(input_updates["preset"]))
                input_updates.pop("preset", None)

            data = current.to_dict()
            for section in ("input", "detector", "tracker"):
                value = updates.get(section)
                if isinstance(value, dict):
                    data[section].update(value)
            for key in ("a4", "publish_hz"):
                if key in updates:
                    data[key] = updates[key]

            new_config = validated(AppConfig.from_dict(data))
            was_running = self._running
            self.engine.configure(new_config)
            self.source = new_source

            if was_running:
                self._stop_runner_locked()
                ok, error = self._start_runner_locked()
                if not ok:
                    self._running = False
                    self._error = error
                    return False, error

            self._error = None
            return True, {
                "ok": True,
                "config": new_config.to_dict(),
                "runtime": self.runtime(),
                "state": self.engine.snapshot(),
            }

    # ------------------------------------------------------------------ state
    def runtime(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "running": self._running,
            "error": self._error,
            "tcp_error": self._tcp_error,
            "samplerate": self.engine.config.input.samplerate,
            "device": self.engine.metadata.get("device"),
            "device_index": self.engine.metadata.get("device_index"),
        }

    @property
    def actual_port(self) -> int:
        if self._httpd is not None:
            return int(self._httpd.server_address[1])
        return int(self.port)

    @property
    def actual_tcp_port(self) -> int | None:
        if self._tcpd is not None:
            return int(self._tcpd.server_address[1])
        return None

    def _add_client(self, client: Client) -> None:
        with self._clients_lock:
            self._clients.add(client)
        self.bus.subscribe(client.publish)

    def _remove_client(self, client: Client) -> None:
        with self._clients_lock:
            self._clients.discard(client)
        self.bus.unsubscribe(client.publish)

    @property
    def simulator(self) -> Simulator | None:
        return self._simulator


def create_server(**kwargs: Any) -> MonitorServer:
    return MonitorServer(**kwargs)