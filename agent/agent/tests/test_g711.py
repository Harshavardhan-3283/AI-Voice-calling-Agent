"""R3: G.711 mu-law conversion (standard sample values, round trip, and audioop parity where available)."""

import struct
import warnings

import pytest
from agent.exotel_stream.g711 import pcm16_to_ulaw, ulaw_to_pcm16


def _pcm(*samples: int) -> bytes:
    return struct.pack(f"<{len(samples)}h", *samples)


def _samples(data: bytes) -> list[int]:
    return list(struct.unpack(f"<{len(data) // 2}h", data))


def test_standard_decode_values():
    # ITU-T G.711 mu-law: 0xFF/0x7F = +/-0, 0x80 = +32124, 0x00 = -32124, 0xFE = +8, 0x7E = -8
    assert _samples(ulaw_to_pcm16(bytes([0xFF, 0x7F, 0x80, 0x00, 0xFE, 0x7E]))) == [0, 0, 32124, -32124, 8, -8]


def test_standard_encode_values():
    # Reference (Sun g711.c / CPython audioop) encoder works on 14-bit input: -1 >> 2 = -1 -> 0x7E
    assert pcm16_to_ulaw(_pcm(0, -1, 32767, -32768, 8, -8)) == bytes([0xFF, 0x7E, 0x80, 0x00, 0xFE, 0x7E])


def test_round_trip_within_quantization_error():
    for s in list(range(-32768, 32768, 37)) + [32767]:
        back = _samples(ulaw_to_pcm16(pcm16_to_ulaw(_pcm(s))))[0]
        # mu-law step size grows with magnitude: error <= half a step (~3.2% of |s|, at least 4)
        assert abs(back - s) <= max(4, abs(s) * 0.032 + 4), (s, back)


def test_sizes_and_odd_input():
    assert len(pcm16_to_ulaw(b"\x00\x00" * 160)) == 160  # 20 ms frame
    assert len(ulaw_to_pcm16(b"\xff" * 160)) == 320
    assert pcm16_to_ulaw(b"\x00\x00\x01") == b"\xff"  # trailing odd byte ignored


def test_parity_with_audioop_when_available():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        try:
            import audioop  # type: ignore[import-not-found]  # removed in Python 3.13
        except ImportError:
            pytest.skip("audioop not available")
    all_ulaw = bytes(range(256))
    assert ulaw_to_pcm16(all_ulaw) == audioop.ulaw2lin(all_ulaw, 2)
    sweep = _pcm(*range(-32768, 32768, 7))
    assert pcm16_to_ulaw(sweep) == audioop.lin2ulaw(sweep, 2)
