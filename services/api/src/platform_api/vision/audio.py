"""How long a recording lasts, read from the file itself (standard library only).

An `.m4a` is an MP4 container: the length of its sound track comes from its sample table
(`stts`) and its header (`mdhd`), and the longer of the two counts. An `.aac` file is a row
of ADTS frames of 1024 samples each. Anything else, or a file that doesn't parse, is a
ValueError. The bytes are never written anywhere.
"""

import struct
from collections.abc import Iterator

_RATES = (
    96000,
    88200,
    64000,
    48000,
    44100,
    32000,
    24000,
    22050,
    16000,
    12000,
    11025,
    8000,
    7350,
)
MAX_BOXES = 10_000
"""A real recording has a few dozen boxes."""


def _boxes(data: bytes, start: int, end: int) -> Iterator[tuple[bytes, int, int]]:
    """(type, body start, body end) of each box between start and end."""
    for _ in range(MAX_BOXES):
        if start == end:
            return
        if start + 8 > end:
            raise ValueError("cut short")
        size, kind = struct.unpack_from(">I4s", data, start)
        head = 8
        if size == 1:
            if start + 16 > end:
                raise ValueError("cut short")
            (size,) = struct.unpack_from(">Q", data, start + 8)
            head = 16
        elif size == 0:
            size = end - start
        if size < head or start + size > end:
            raise ValueError("cut short")
        yield kind, start + head, start + size
        start += size
    raise ValueError("too many boxes")


def _find(data: bytes, start: int, end: int, *path: bytes) -> Iterator[tuple[int, int]]:
    for kind, body, stop in _boxes(data, start, end):
        if kind == path[0]:
            if len(path) == 1:
                yield body, stop
            else:
                yield from _find(data, body, stop, *path[1:])


def _sound_track_s(data: bytes, start: int, end: int) -> float | None:
    """The length of the track at [start, end) (a `trak`), None if it isn't sound."""
    handlers = list(_find(data, start, end, b"mdia", b"hdlr"))
    if not handlers or data[handlers[0][0] + 8 : handlers[0][0] + 12] != b"soun":
        return None
    header = next(iter(_find(data, start, end, b"mdia", b"mdhd")), None)
    if header is None:
        raise ValueError("no media header")
    body = header[0]
    if data[body] == 1:
        scale, duration = struct.unpack_from(">IQ", data, body + 20)
    else:
        scale, duration = struct.unpack_from(">II", data, body + 12)
    samples = 0
    for table, stop in _find(data, start, end, b"mdia", b"minf", b"stbl", b"stts"):
        (entries,) = struct.unpack_from(">I", data, table + 4)
        if table + 8 + 8 * entries > stop:
            raise ValueError("cut short")
        for i in range(entries):
            count, delta = struct.unpack_from(">II", data, table + 8 + 8 * i)
            samples += count * delta
    if not scale:
        raise ValueError("no time scale")
    return float(max(samples, duration)) / float(scale)


def _mp4_s(data: bytes) -> float:
    lengths = [
        length
        for start, end in _find(data, 0, len(data), b"moov", b"trak")
        if (length := _sound_track_s(data, start, end)) is not None
    ]
    if not lengths:
        raise ValueError("no sound track")
    return max(lengths)


def _adts_s(data: bytes) -> float:
    at, seconds = 0, 0.0
    if data[:3] == b"ID3" and len(data) >= 10:  # a tag some recorders put first
        size = 0
        for byte in data[6:10]:
            size = (size << 7) | (byte & 0x7F)
        at = 10 + size
    while at < len(data):
        if at + 7 > len(data) or data[at] != 0xFF or data[at + 1] & 0xF6 != 0xF0:
            raise ValueError("not an AAC frame")
        rate = (data[at + 2] >> 2) & 0x0F
        length = (
            ((data[at + 3] & 0x03) << 11) | (data[at + 4] << 3) | (data[at + 5] >> 5)
        )
        if rate >= len(_RATES) or length < 7 or at + length > len(data):
            raise ValueError("not an AAC frame")
        seconds += 1024 * ((data[at + 6] & 0x03) + 1) / _RATES[rate]
        at += length
    return seconds


def duration_s(data: bytes, content_type: str) -> float:
    """`content_type` is "audio/mp4" or "audio/aac". Raises ValueError."""
    try:
        return _mp4_s(data) if content_type == "audio/mp4" else _adts_s(data)
    except (struct.error, IndexError):
        raise ValueError("cut short") from None
