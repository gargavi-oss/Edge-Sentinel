"""Places packets can come from: the USB serial port or a recorded file."""

from __future__ import annotations

import contextlib
from pathlib import Path
from typing import BinaryIO

import serial

from edgesentinel.application.ports import ByteSource, SourceExhausted, SourceUnavailable
from edgesentinel.domain import icd


class SerialSource:
    """UART 8N1 (ICD 3.6). Any port error surfaces as ``SourceUnavailable``."""

    def __init__(self, port: str, baud: int = icd.UART_BAUD, timeout_s: float = 0.1) -> None:
        self._port_name = port
        self._baud = baud
        self._timeout_s = timeout_s
        self._port: serial.Serial | None = None

    def open(self) -> None:
        try:
            self._port = serial.Serial(self._port_name, self._baud, timeout=self._timeout_s)
        except (serial.SerialException, OSError) as error:
            raise SourceUnavailable(str(error)) from error

    def read(self) -> bytes:
        if self._port is None:
            raise SourceUnavailable("port is not open")
        try:
            # Take everything waiting; otherwise block briefly for the next byte.
            return bytes(self._port.read(max(1, self._port.in_waiting)))
        except (serial.SerialException, OSError) as error:
            raise SourceUnavailable(str(error)) from error

    def close(self) -> None:
        port, self._port = self._port, None
        if port is not None:
            with contextlib.suppress(serial.SerialException, OSError):  # already unplugged
                port.close()


class FileSource:
    """A raw capture, read as fast as storage accepts it."""

    def __init__(self, path: Path, chunk_bytes: int = 64 * 1024) -> None:
        self._path = path
        self._chunk_bytes = chunk_bytes
        self._file: BinaryIO | None = None

    def open(self) -> None:
        self._file = self._path.open("rb")

    def read(self) -> bytes:
        assert self._file is not None, "open() first"
        chunk = self._file.read(self._chunk_bytes)
        if not chunk:
            raise SourceExhausted
        return chunk

    def close(self) -> None:
        if self._file is not None:
            self._file.close()
            self._file = None


class CapturingSource:
    """Decorator that also saves the raw bytes, to settle who is wrong (handbook 5)."""

    def __init__(self, inner: ByteSource, path: Path) -> None:
        self._inner = inner
        self._path = path
        self._file: BinaryIO | None = None

    def open(self) -> None:
        self._inner.open()
        if self._file is None:
            self._file = self._path.open("ab")

    def read(self) -> bytes:
        chunk = self._inner.read()
        if chunk and self._file is not None:
            self._file.write(chunk)
        return chunk

    def close(self) -> None:
        self._inner.close()
        if self._file is not None:
            self._file.close()
            self._file = None
