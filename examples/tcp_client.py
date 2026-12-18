#!/usr/bin/env python3
"""Cliente TCP genérico para GuitarScope (servidor -> cliente, JSON Lines).

Ejemplo de integración para cualquier motor/proceso. El control de la
configuración se hace por HTTP (ver docs/PROTOCOL.md) o con la librería
Python; este cliente solo consume eventos.

Uso:
    python examples/tcp_client.py --host 127.0.0.1 --port 8766
"""

from __future__ import annotations

import argparse
import json
import socket
import sys


def main() -> int:
    parser = argparse.ArgumentParser(description="Cliente TCP JSON Lines de GuitarScope")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--states", action="store_true", help="También mostrar los estados periódicos")
    args = parser.parse_args()

    try:
        sock = socket.create_connection((args.host, args.port), timeout=5)
    except OSError as exc:
        print(f"No se pudo conectar a {args.host}:{args.port}: {exc}", file=sys.stderr)
        return 2

    print(f"Conectado a {args.host}:{args.port}. Ctrl+C para salir.", file=sys.stderr)
    ons = 0
    try:
        with sock, sock.makefile("rb") as stream:
            for line in stream:
                if not line.strip():
                    continue
                try:
                    message = json.loads(line)
                except json.JSONDecodeError:
                    continue
                for event in message.get("events", []):
                    if event.get("type") == "note_on":
                        ons += 1
                        print(
                            f"ON  {event.get('name'):>5} midi={event.get('midi'):>3} "
                            f"freq={event.get('freq', 0):7.2f} cents={event.get('cents', 0):+6.1f} "
                            f"conf={event.get('confidence', 0):.2f} reason={event.get('reason')}"
                        )
                    elif event.get("type") == "note_off":
                        print(
                            f"OFF {event.get('name'):>5} midi={event.get('midi'):>3} "
                            f"dur={event.get('duration_ms', 0)} ms reason={event.get('reason')}"
                        )
                if args.states and message.get("type") == "state":
                    print(
                        f"    state rms={message.get('rms_db', 0):.1f} dBFS "
                        f"gate={message.get('gate_db', 0):.1f} dB "
                        f"note={message.get('name') or '-'}"
                    )
    except KeyboardInterrupt:
        pass
    finally:
        print(f"Eventos de nota recibidos: {ons}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())