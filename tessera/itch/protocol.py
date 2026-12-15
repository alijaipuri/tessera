"""
NASDAQ TotalView-ITCH 5.0 binary protocol (the subset that drives the book).

File framing follows NASDAQ's published sample files: every message is preceded
by a 2-byte big-endian length. All integers are big-endian; prices are
Price(4) = integer in 1/10000 dollars; timestamps are 6-byte nanoseconds since
midnight (decoded here as a 2-byte high part + 4-byte low part).

Spec: https://www.nasdaqtrader.com/content/technicalsupport/specifications/dataproducts/NQTVITCHspecification.pdf
"""
from __future__ import annotations

import struct

# Common header: type(c) locate(H) tracking(H) ts_hi(H) ts_lo(I) -> 11 bytes
MSG = {
    b"S": struct.Struct(">cHHHIc"),                    # System Event                 12
    b"R": struct.Struct(">cHHHI8sccIcc2scccccIc"),     # Stock Directory              39
    b"A": struct.Struct(">cHHHIQcI8sI"),               # Add Order (no MPID)          36
    b"F": struct.Struct(">cHHHIQcI8sI4s"),             # Add Order with MPID          40
    b"E": struct.Struct(">cHHHIQIQ"),                  # Order Executed               31
    b"C": struct.Struct(">cHHHIQIQcI"),                # Order Executed With Price    36
    b"X": struct.Struct(">cHHHIQI"),                   # Order Cancel                 23
    b"D": struct.Struct(">cHHHIQ"),                    # Order Delete                 19
    b"U": struct.Struct(">cHHHIQQII"),                 # Order Replace                35
    b"P": struct.Struct(">cHHHIQcI8sIQ"),              # Trade (non-cross)            44
}
EXPECTED_SIZES = {b"S": 12, b"R": 39, b"A": 36, b"F": 40, b"E": 31, b"C": 36,
                  b"X": 23, b"D": 19, b"U": 35, b"P": 44}

LEN = struct.Struct(">H")
PRICE_SCALE = 10_000  # Price(4)

# System event codes
START_OF_MESSAGES, START_OF_SYSTEM, START_OF_MARKET = b"O", b"S", b"Q"
END_OF_MARKET, END_OF_SYSTEM, END_OF_MESSAGES = b"M", b"E", b"C"


def split_ts(ts: int) -> tuple[int, int]:
    return (ts >> 32) & 0xFFFF, ts & 0xFFFFFFFF


def pad_symbol(sym: str) -> bytes:
    return sym.encode("ascii")[:8].ljust(8)


def fmt_ns(ts: int) -> str:
    """ns since midnight -> HH:MM:SS.nnnnnnnnn"""
    s, ns = divmod(ts, 1_000_000_000)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    return f"{h:02d}:{m:02d}:{s:02d}.{ns:09d}"


class ItchWriter:
    """Encodes book events as length-prefixed ITCH 5.0 messages."""

    def __init__(self, path: str | None = None):
        self.path = path
        self.buf = bytearray()
        self.tracking = 0
        self.count = 0

    def _emit(self, st: struct.Struct, *fields) -> None:
        payload = st.pack(*fields)
        self.buf += LEN.pack(len(payload))
        self.buf += payload
        self.count += 1

    def system_event(self, ts: int, code: bytes) -> None:
        hi, lo = split_ts(ts)
        self._emit(MSG[b"S"], b"S", 0, 0, hi, lo, code)

    def stock_directory(self, ts: int, locate: int, symbol: str, round_lot: int = 100) -> None:
        hi, lo = split_ts(ts)
        self._emit(MSG[b"R"], b"R", locate, 0, hi, lo, pad_symbol(symbol), b"Q", b"N",
                   round_lot, b"N", b"C", b"Z ", b"P", b"N", b"N", b"1", b"N", 0, b"N")

    def add(self, ts: int, locate: int, oid: int, side: int, qty: int, symbol: bytes, price: int) -> None:
        hi, lo = split_ts(ts)
        self._emit(MSG[b"A"], b"A", locate, 0, hi, lo, oid, b"B" if side > 0 else b"S", qty, symbol, price)

    def executed(self, ts: int, locate: int, oid: int, qty: int, match: int) -> None:
        hi, lo = split_ts(ts)
        self._emit(MSG[b"E"], b"E", locate, 0, hi, lo, oid, qty, match)

    def cancel(self, ts: int, locate: int, oid: int, qty: int) -> None:
        hi, lo = split_ts(ts)
        self._emit(MSG[b"X"], b"X", locate, 0, hi, lo, oid, qty)

    def delete(self, ts: int, locate: int, oid: int) -> None:
        hi, lo = split_ts(ts)
        self._emit(MSG[b"D"], b"D", locate, 0, hi, lo, oid)

    def replace(self, ts: int, locate: int, oid: int, new_oid: int, qty: int, price: int) -> None:
        hi, lo = split_ts(ts)
        self._emit(MSG[b"U"], b"U", locate, 0, hi, lo, oid, new_oid, qty, price)

    def save(self, path: str | None = None) -> str:
        path = path or self.path
        with open(path, "wb") as f:
            f.write(self.buf)
        return path


def iter_raw(path: str, chunk_size: int = 1 << 26):
    """Yield (payload memoryview) for every message in a (optionally .gz) ITCH
    file, streaming in chunks so multi-GB real NASDAQ files fit in memory."""
    if path.endswith(".gz"):
        import gzip
        f = gzip.open(path, "rb")
    else:
        f = open(path, "rb")
    with f:
        tail = b""
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            data = tail + chunk
            mv = memoryview(data)
            n = len(data)
            off = 0
            while off + 2 <= n:
                ln = (data[off] << 8) | data[off + 1]
                end = off + 2 + ln
                if end > n:
                    break
                yield mv[off + 2:end]
                off = end
            tail = data[off:]


def decode(payload) -> tuple:
    """Decode one message payload to a tuple (type, locate, ts, *fields). Slow path,
    convenient for inspection; the replayer uses an inlined fast path."""
    t = bytes(payload[:1])
    st = MSG.get(t)
    if st is None:
        return (t,)
    f = st.unpack_from(payload)
    ts = (f[3] << 32) | f[4]
    return (t, f[1], ts) + f[5:]
