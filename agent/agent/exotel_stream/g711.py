"""G.711 mu-law <-> 16-bit linear PCM (ITU-T G.711), pure Python with lookup tables.

Twilio Media Streams carry base64 `audio/x-mulaw` at 8 kHz mono; the agent works in 8 kHz PCM16 LE.
`audioop` is not used (removed in Python 3.13).
"""

import sys
from array import array

_BIAS = 0x84
# Reference encoder (Sun g711.c, as in CPython's audioop): 14-bit input, segment end points.
_SEG_UEND = (0x3F, 0x7F, 0xFF, 0x1FF, 0x3FF, 0x7FF, 0xFFF, 0x1FFF)
_CLIP14 = 8159


def _encode_sample(sample: int) -> int:
    pcm = sample >> 2  # 16-bit -> 14-bit (arithmetic shift)
    if pcm < 0:
        pcm = -pcm
        mask = 0x7F
    else:
        mask = 0xFF
    if pcm > _CLIP14:
        pcm = _CLIP14
    pcm += _BIAS >> 2
    seg = 0
    while seg < 8 and pcm > _SEG_UEND[seg]:
        seg += 1
    if seg >= 8:
        return 0x7F ^ mask
    return ((seg << 4) | ((pcm >> (seg + 1)) & 0x0F)) ^ mask


def _decode_byte(byte: int) -> int:
    byte = ~byte & 0xFF
    sign = byte & 0x80
    exponent = (byte >> 4) & 0x07
    mantissa = byte & 0x0F
    magnitude = ((mantissa << 3) + _BIAS) << exponent
    magnitude -= _BIAS
    return -magnitude if sign else magnitude


# Decode: 256 entries. Encode: one entry per 16-bit value (index = sample & 0xFFFF).
_DECODE = array("h", (_decode_byte(b) for b in range(256)))
_ENCODE = bytes(_encode_sample(s - 65536 if s >= 32768 else s) for s in range(65536))


def ulaw_to_pcm16(data: bytes) -> bytes:
    """mu-law bytes -> little-endian PCM16 (2 bytes per input byte)."""
    table = _DECODE
    out = array("h", (table[b] for b in data))
    if out.itemsize != 2:  # pragma: no cover - array('h') is 16-bit on all supported platforms
        raise RuntimeError("unexpected array item size")
    if sys.byteorder != "little":  # pragma: no cover
        out.byteswap()
    return out.tobytes()


def pcm16_to_ulaw(data: bytes) -> bytes:
    """Little-endian PCM16 -> mu-law (1 byte per sample). A trailing odd byte is ignored."""
    if len(data) % 2:
        data = data[:-1]
    samples = array("h")
    samples.frombytes(data)
    if sys.byteorder != "little":  # pragma: no cover
        samples.byteswap()
    table = _ENCODE
    return bytes(table[s & 0xFFFF] for s in samples)
