"""Finds USB serial ports and writes the command that records from one."""

from __future__ import annotations

import os
import shlex
import sys
from dataclasses import dataclass
from pathlib import Path

from serial.tools import list_ports

_FTDI_VENDOR_ID = 0x0403


@dataclass(frozen=True, slots=True)
class UsbPort:
    device: str
    description: str
    likely: bool


def list_usb_ports() -> list[UsbPort]:
    """USB ports only; Macs also list Bluetooth ones, which never carry the FPGA."""
    ports = sorted((p for p in list_ports.comports() if p.vid is not None), key=lambda p: p.device)
    ftdi = [p.device for p in ports if p.vid == _FTDI_VENDOR_ID]
    # ICD 3.6: the UART is usually the higher-numbered port of the FT2232H.
    likely = ftdi[-1] if ftdi else None
    return [UsbPort(p.device, p.description or p.device, p.device == likely) for p in ports]


def ingest_command(port: str, session_id: int) -> str:
    arguments = ["-m", "host.ingest", "--port", port, "--session-id", str(session_id)]
    if os.name == "nt":
        # PowerShell and cmd quote differently; plain words work in both.
        return " ".join(["python", *arguments])
    folder = Path.cwd()
    python = Path(sys.executable)
    if python.is_relative_to(folder):
        python = python.relative_to(folder)
    return f"cd {shlex.quote(str(folder))} && {shlex.join([str(python), *arguments])}"
