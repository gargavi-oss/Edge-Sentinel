import pytest
from conftest import make_packet

from edgesentinel.domain import icd
from edgesentinel.domain.errors import CrcMismatchError
from edgesentinel.domain.hysteresis import HysteresisMachine
from edgesentinel.domain.models import MachineState, SessionKind, excluded_reasons
from edgesentinel.domain.packet import FeaturesPacket, crc16
from edgesentinel.domain.stream import SequenceTracker, StreamParser


def test_icd_constants_agree_with_the_handbook_tables() -> None:
    assert icd.NUM_BANDS == 31
    assert icd.BAND_EDGES_BINS[8:10] == (32, 64)
    assert icd.BAND_EDGES_HZ[-1] == pytest.approx(5000, abs=0.1)
    assert icd.BAND_EDGES_HZ[9] == pytest.approx(416.7, abs=0.05)
    assert pytest.approx(13.021, abs=0.001) == icd.PACKET_RATE_HZ


def test_crc_check_value() -> None:
    assert crc16(b"123456789") == 0x29B1


def test_header_matches_the_reference_packet_in_icd_3_4() -> None:
    raw = make_packet(seq=1, ts_ms=1234, temp_centi=2450, flags=8).encode()
    assert len(raw) == 221
    assert raw[:15] == bytes.fromhex("a55a010101 00d2040000 cf00920908".replace(" ", ""))


def test_packet_round_trip_and_crc_failure() -> None:
    packet = make_packet(seq=65535, temp_centi=icd.TEMP_INVALID)
    raw = packet.encode()
    assert FeaturesPacket.decode(raw) == packet
    with pytest.raises(CrcMismatchError):
        FeaturesPacket.decode(raw[:50] + bytes([raw[50] ^ 1]) + raw[51:])


def stream(count: int, first: int = 0) -> list[bytes]:
    return [make_packet(seq).encode() for seq in range(first, first + count)]


@pytest.mark.parametrize("chunk", [1, 7, 221, 5000])
def test_parser_accepts_any_chunking(chunk: int) -> None:
    data = b"".join(stream(10))
    parser = StreamParser()
    packets = [p for i in range(0, len(data), chunk) for p in parser.feed(data[i : i + chunk])]
    assert [p.seq for p in packets] == list(range(10))
    assert (parser.crc_errors, parser.resyncs) == (0, 0)


def test_joining_mid_packet_is_not_a_resync() -> None:
    parser = StreamParser()
    assert len(parser.feed(b"".join(stream(3))[100:])) == 2
    assert (parser.crc_errors, parser.resyncs) == (0, 0)


def test_damaged_packet_counts_one_crc_error_and_keeps_framing() -> None:
    raw = stream(3)
    raw[1] = raw[1][:100] + bytes([raw[1][100] ^ 0xFF]) + raw[1][101:]
    parser = StreamParser()
    assert [p.seq for p in parser.feed(b"".join(raw))] == [0, 2]
    assert (parser.crc_errors, parser.resyncs) == (1, 0)


def test_missing_bytes_count_as_a_resync() -> None:
    raw = stream(4)
    raw[1] = raw[1][:60]
    parser = StreamParser()
    assert [p.seq for p in parser.feed(b"".join(raw))] == [0, 2, 3]
    assert parser.resyncs == 1


def test_parser_survives_random_bytes_and_recovers() -> None:
    import random

    rng = random.Random(0)
    parser = StreamParser()
    parser.feed(rng.randbytes(50_000) + icd.SOF * 100)
    assert [p.seq for p in parser.feed(b"".join(stream(3)))][-1] == 2


def test_sequence_wrap_loss_repeat_and_reset() -> None:
    tracker = SequenceTracker()
    for seq, ts in [(65534, 1000), (65535, 1077), (0, 1154), (3, 1384), (3, 1384), (0, 154)]:
        tracker.observe(make_packet(seq, ts_ms=ts))
    assert (tracker.lost, tracker.repeated, tracker.device_resets) == (2, 1, 1)


def test_flag_rules() -> None:
    assert excluded_reasons(0x00) == excluded_reasons(0x04) == []
    assert excluded_reasons(0x0B) == ["SAT", "OVR", "TEST"]
    assert not SessionKind.DATA.accepts(make_packet(flags=8))
    assert SessionKind.TEST.accepts(make_packet(flags=8))


def test_hysteresis_meets_the_it6_limits() -> None:
    machine = HysteresisMachine()
    states = [machine.update(True) for _ in range(10)]
    assert states[1] is MachineState.NORMAL
    assert states[2] is MachineState.WATCH
    assert states[9] is MachineState.ALARM
    states = [machine.update(False) for _ in range(20)]
    assert states[0] is MachineState.ALARM
    assert states[-1] is MachineState.NORMAL


def test_one_odd_reading_does_not_change_the_state() -> None:
    machine = HysteresisMachine()
    assert {machine.update(i % 5 == 0) for i in range(50)} == {MachineState.NORMAL}
