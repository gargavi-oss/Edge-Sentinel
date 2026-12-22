"""Compare with the team's golden vectors (package v1.2) when they are present.

Set EDGESENTINEL_VECTORS, or keep fpga/vectors next to the backend folder.
"""

import os
from pathlib import Path

import numpy as np
import pytest

from edgesentinel.domain.packet import FeaturesPacket
from edgesentinel.infrastructure.simulation.device import load_test_vector
from edgesentinel.infrastructure.simulation.features import extract

VECTORS = Path(
    os.environ.get("EDGESENTINEL_VECTORS", Path(__file__).parents[2] / "fpga" / "vectors")
)
pytestmark = pytest.mark.skipif(
    not (VECTORS / "x.hex").exists(), reason=f"golden vectors not found in {VECTORS}"
)


def test_bands_match_the_golden_model() -> None:
    [axis] = extract(np.stack([load_test_vector(str(VECTORS / "x.hex"))]))
    golden = tuple(int(word, 16) for word in (VECTORS / "bands.hex").read_text().split())
    assert axis.bands == golden


def test_reference_packet_decodes_and_re_encodes() -> None:
    raw = bytes.fromhex("".join((VECTORS / "pkt.hex").read_text().split()))
    packet = FeaturesPacket.decode(raw)
    assert (packet.seq, packet.ts_ms, packet.temp_centi, packet.flags) == (1, 1234, 2450, 8)
    assert packet.encode() == raw
