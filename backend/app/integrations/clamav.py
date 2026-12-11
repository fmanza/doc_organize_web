"""Cliente mínimo de ``clamd`` (ClamAV) por TCP con el protocolo ``INSTREAM``, sin dependencias.

El fichero se envía por trozos (``<longitud de 4 bytes><datos>`` y un trozo de longitud 0 al final) y ``clamd``
responde ``stream: OK``, ``stream: <firma> FOUND`` o un error. Nunca se manda el nombre del fichero.
"""

from __future__ import annotations

import socket
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Protocol

CHUNK: Final = 1024 * 1024


@dataclass(frozen=True)
class ScanVerdict:
    """Resultado del análisis: ``clean``, ``infected`` (con ``signature``) o ``unavailable`` (sin respuesta válida)."""

    status: str
    signature: str | None = None


class Scanner(Protocol):
    """Antivirus: analiza un fichero (síncrono, como el worker)."""

    def scan(self, path: Path) -> ScanVerdict: ...


class ClamdScanner:
    """``clamd`` en ``host:port``; cualquier fallo de red o respuesta inesperada es ``unavailable`` (*fail-closed*)."""

    def __init__(self, host: str, port: int, *, timeout: float) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout

    def scan(self, path: Path) -> ScanVerdict:
        try:
            with socket.create_connection((self.host, self.port), timeout=self.timeout) as conn:
                conn.sendall(b"zINSTREAM\0")
                with path.open("rb") as handle:
                    while chunk := handle.read(CHUNK):
                        conn.sendall(struct.pack("!L", len(chunk)) + chunk)
                conn.sendall(struct.pack("!L", 0))
                reply = b""
                while not reply.endswith(b"\0"):
                    part = conn.recv(4096)
                    if not part:
                        break
                    reply += part
        except OSError:
            return ScanVerdict("unavailable")
        return parse_reply(reply)

    def ping(self) -> bool:
        """Si ``clamd`` responde (para el estado de las subidas)."""
        try:
            with socket.create_connection((self.host, self.port), timeout=min(self.timeout, 5)) as conn:
                conn.sendall(b"zPING\0")
                return conn.recv(16).startswith(b"PONG")
        except OSError:
            return False


def parse_reply(reply: bytes) -> ScanVerdict:
    """Interpreta la respuesta de ``clamd`` a ``INSTREAM``.

    Example:
        >>> parse_reply(b"stream: OK\\0")
        ScanVerdict(status='clean', signature=None)
        >>> parse_reply(b"stream: Eicar-Signature FOUND\\0")
        ScanVerdict(status='infected', signature='Eicar-Signature')
        >>> parse_reply(b"INSTREAM size limit exceeded. ERROR\\0").status
        'unavailable'
    """
    text = reply.rstrip(b"\0").decode("utf-8", "replace").strip()
    if text == "stream: OK":
        return ScanVerdict("clean")
    if text.startswith("stream: ") and text.endswith(" FOUND"):
        return ScanVerdict("infected", text[len("stream: ") : -len(" FOUND")][:128])
    return ScanVerdict("unavailable")
