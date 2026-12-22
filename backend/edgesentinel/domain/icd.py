"""Constants from the interface contract (ICD v1.0).

These mirror ``golden/config.py``. Change them only through ICD change control
(handbook 3.10), never to make code pass.
"""

from __future__ import annotations

from enum import IntFlag
from typing import Final, Literal

ICD_VERSION: Final = "1.0"

# 3.3 Window and bands
SAMPLE_RATE_HZ: Final = 80_000 / 3  # 26 666.67 Hz, fixed by the sensor
WINDOW_SAMPLES: Final = 4096
HOP_SAMPLES: Final = 2048
WINDOW_PERIOD_S: Final = HOP_SAMPLES / SAMPLE_RATE_HZ  # 76.8 ms
PACKET_RATE_HZ: Final = 1 / WINDOW_PERIOD_S  # 13.021 /s
BIN_WIDTH_HZ: Final = SAMPLE_RATE_HZ / WINDOW_SAMPLES

# Eight fine bands of 4 bins, then 23 bands of 32 bins.
BAND_EDGES_BINS: Final[tuple[int, ...]] = (*range(0, 32, 4), *range(32, 769, 32))
NUM_BANDS: Final = len(BAND_EDGES_BINS) - 1
BAND_EDGES_HZ: Final[tuple[float, ...]] = tuple(b * BIN_WIDTH_HZ for b in BAND_EDGES_BINS)

# 3.2 Units
COUNTS_PER_G: Final = 8197
TEMP_INVALID: Final = -32768
TEMP_COUNTS_PER_C: Final = 100
LOG2_ENERGY_SCALE: Final = 1024

# 3.4 Packet v1
SOF: Final = b"\xa5\x5a"
PACKET_VERSION: Final = 1
TYPE_FEATURES: Final = 0x01
PAYLOAD_BYTES: Final = 207
HEADER_BYTES: Final = 12
PACKET_BYTES: Final = 221
SEQ_MODULO: Final = 1 << 16

# 3.6 Link
UART_BAUD: Final = 921_600
LINK_TIMEOUT_S: Final = 2.0

Axis = Literal["x", "y", "z"]
AXES: Final[tuple[Axis, ...]] = ("x", "y", "z")


class Flags(IntFlag):
    """3.5 Flags byte."""

    NONE = 0
    SAT = 0x01
    OVR = 0x02
    TEMP_ERR = 0x04
    TEST = 0x08


FLAGS_RESERVED_MASK: Final = 0xF0
# Windows carrying any of these never reach training or alarm decisions.
FLAGS_EXCLUDED_FROM_INFERENCE: Final = Flags.SAT | Flags.OVR | Flags.TEST
