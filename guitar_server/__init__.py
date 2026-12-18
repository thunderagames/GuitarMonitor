"""Servidor local de GuitarScope: HTTP/SSE y TCP para consumir los eventos."""

from .server import MonitorServer

__all__ = ["MonitorServer"]