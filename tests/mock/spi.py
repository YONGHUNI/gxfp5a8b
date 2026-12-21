"""SPI callback ABI and in-memory TLS bus for C tests."""
import ctypes as c
import errno

Xfer = c.CFUNCTYPE(c.c_int, c.c_void_p, c.c_void_p, c.c_size_t, c.c_void_p, c.c_size_t)
Clock = c.CFUNCTYPE(c.c_uint64, c.c_void_p)
Edge = c.CFUNCTYPE(c.c_int, c.c_void_p, c.c_uint64, c.POINTER(c.c_uint64))
Delay = c.CFUNCTYPE(c.c_int, c.c_void_p, c.c_uint)


class IO(c.Structure):
    _fields_ = [("ctx", c.c_void_p), ("xfer", Xfer), ("now_ns", Clock),
                ("edge", Edge), ("delay_ms", Delay)]


class Bus:
    def __init__(self):
        self.io = IO()
        self.io.xfer = Xfer(self.transfer)
        self.pending = []
        self.writes = []
        self.calls = 0
        self.fail_at = None
        self.mismatch = False

    def queue(self, frame):
        addr = b"\xf0\x40\x62" if frame[0] == 0xb2 else b"\xf0\x3b\x04"
        body = frame[4:] + b"\xff" * (len(frame) % 2)
        self.pending.extend([(b"\xf0\x3b\x00", b""), (b"\xf1", frame[:4]),
                             (addr, b""), (b"\xf1", body)])

    def transfer(self, _, tx, n, rx, size):
        self.calls += 1
        if self.calls == self.fail_at:
            return -errno.EIO
        data = c.string_at(tx, n)
        if not self.pending and not size:
            self.writes.append(data)
            return 0
        if not self.pending:
            self.mismatch = True
            return -errno.EPROTO
        request, reply = self.pending.pop(0)
        if data != request or size != len(reply):
            self.mismatch = True
            return -errno.EPROTO
        if size:
            c.memmove(rx, reply, size)
        return 0
