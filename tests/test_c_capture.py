"""Synthetic plaintext frames and explicit finger events, no device I/O."""
import ctypes as c
import errno
from pathlib import Path
import subprocess

import pytest


class Capture(c.Structure):
    _fields_ = [("phase", c.c_int), ("layout", c.c_int),
                ("used", c.c_size_t), ("frame", c.c_uint8 * 14260)]


def configure_reference(dll):
    pixel = c.POINTER(c.c_uint16)
    dll.gx_reference_median.argtypes = [pixel, pixel, pixel, c.c_size_t, pixel, c.c_size_t]
    dll.gx_contact_span.argtypes = [pixel, pixel, c.c_size_t]


@pytest.fixture(scope="module")
def lib(tmp_path_factory):
    so = tmp_path_factory.mktemp("capture") / "capture.so"
    src = Path(__file__).resolve().parents[1] / "driver/gx-capture.c"
    subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                    "-shared", "-fPIC", str(src), "-o", str(so)], check=True)
    dll = c.CDLL(str(so))
    ptr = c.POINTER(Capture)
    dll.gx_finger_down.argtypes = [ptr, c.c_int]
    dll.gx_finger_up.argtypes = [ptr]
    dll.gx_capture_cancel.argtypes = [ptr]
    dll.gx_capture_cancel.restype = None
    dll.gx_capture_finish.argtypes = [ptr, c.POINTER(c.c_uint16), c.c_size_t]
    dll.gx_capture_feed.argtypes = [ptr, c.c_char_p, c.c_size_t]
    dll.gx_correct_preview.argtypes = [c.POINTER(c.c_uint16), c.POINTER(c.c_uint16),
                                       c.c_size_t, c.POINTER(c.c_uint8), c.c_size_t]
    dll.gx_correct_bounded.argtypes = dll.gx_correct_preview.argtypes + [c.c_uint]
    configure_reference(dll)
    return dll


@pytest.fixture(params=[0, 1], ids=["usb", "spi"])
def frame(request):
    layout = request.param
    # Fixed vector includes different high and low nibbles in each sample.
    row = bytes.fromhex("6a bc 23 45 fe d1") + bytes(126)
    return layout, b"H" * (8 * layout) + row * 80 + b"T" * (4 + layout)


Pixels = c.c_uint16 * 5120


def test_capture(lib, frame):
    layout, data = frame
    state = Capture()
    out = Pixels()
    assert lib.gx_finger_down(state, layout) == 0
    for b in data:
        assert lib.gx_capture_feed(state, bytes([b]), 1) == 0
    assert lib.gx_capture_finish(state, out, len(out)) == 0
    assert not any(state.frame)
    expected = [0xabc, 0x456, 0x123, 0xfed] + [0] * 60
    assert list(out) == (expected * 80 if layout else [v for v in expected for _ in range(80)])
    assert lib.gx_capture_finish(state, out, len(out)) == -errno.EPROTO
    assert lib.gx_finger_down(state, layout) == -errno.EBUSY
    assert lib.gx_finger_up(state) == 0
    assert not any(bytes(state))


@pytest.mark.parametrize("fault,err", [
    ("truncated", errno.EMSGSIZE), ("oversize", errno.EMSGSIZE),
    ("other-layout", errno.EMSGSIZE), ("padding", errno.EPROTO),
    ("short-output", errno.ENOSPC),
])
def test_fail_closed(lib, frame, fault, err):
    layout, data = frame
    state = Capture()
    out = Pixels(*([0xbeef] * 5120))
    if fault == "other-layout":
        layout ^= 1
    elif fault == "padding":
        pos = layout * 8 + 10559
        data = data[:pos] + b"!" + data[pos+1:]
    elif fault == "oversize":
        data += b"!"
    elif fault == "truncated":
        data = data[:-1]
    assert lib.gx_finger_down(state, layout) == 0
    rc = lib.gx_capture_feed(state, data, len(data))
    if rc == 0:
        rc = lib.gx_capture_finish(state, out, len(out) - (fault == "short-output"))
    assert rc == -err
    assert not any(state.frame) and not state.used
    assert set(out) == {0xbeef}
    assert lib.gx_capture_feed(state, b"x", 1) == -errno.EPROTO
    assert lib.gx_finger_up(state) == 0


def test_cancel_and_early_release(lib):
    state = Capture()
    assert lib.gx_finger_down(state, 3) == -errno.EINVAL
    assert lib.gx_capture_feed(state, b"x", 1) == -errno.EPROTO
    assert lib.gx_finger_down(state, 1) == 0
    assert lib.gx_capture_feed(state, b"x", 1) == 0
    assert lib.gx_finger_down(state, 0) == -errno.EBUSY
    assert lib.gx_finger_up(state) == -errno.ECANCELED
    assert not any(bytes(state))
    assert lib.gx_finger_down(state, 0) == 0
    assert lib.gx_capture_feed(state, b"x", 1) == 0
    lib.gx_capture_cancel(state)
    assert not any(bytes(state))


def test_signed_contrast_with_outliers(lib):
    bg = Pixels(*([2048] * 5120))
    raw = Pixels(*([1948, 2048, 2148, 2048] * 1280))
    raw[0], raw[1] = 0, 4095
    out = (c.c_uint8 * 5120)()
    assert lib.gx_correct_preview(raw, bg, len(raw), out, len(out)) == 0
    assert list(out[:8]) == [0, 255, 255, 128, 0, 128, 255, 128]


@pytest.mark.parametrize("case,err", [
    ("flat", errno.ENODATA), ("weak", errno.ENODATA),
    ("bad-raw", errno.ERANGE), ("bad-bg", errno.ERANGE),
    ("short-input", errno.EINVAL), ("short-output", errno.ENOSPC),
])
def test_correction_rejection_does_not_publish(lib, case, err):
    bg, raw = Pixels(), Pixels()
    if case == "weak":
        raw[::2] = [15] * 2560
    if case == "bad-raw":
        raw[-1] = 4096
    if case == "bad-bg":
        bg[-1] = 65535
    out = (c.c_uint8 * 5120)(*([123] * 5120))
    assert lib.gx_correct_preview(raw, bg, len(raw) - (case == "short-input"),
                                  out, len(out) - (case == "short-output")) == -err
    assert set(out) == {123}


def test_bounded_gradient_tradeoff(lib):
    # A clean gradient has real intermediate levels. Assuming noise where
    # there is none clips useful detail, so this must remain opt-in.
    target = list(range(256)) * 20
    raw = Pixels(*(1900 + v for v in target))
    bg = Pixels(*([2000] * len(raw)))
    out = (c.c_uint8 * len(raw))()
    assert lib.gx_correct_preview(raw, bg, len(raw), out, len(out)) == 0
    assert list(out) == sorted(out[:256]) * 20
    assert len(set(out)) == 252
    assert lib.gx_correct_bounded(raw, bg, len(raw), out, len(out), 5) == 0
    assert len(set(out)) == 232
    assert list(out) == sorted(out[:256]) * 20
    assert out[127:129] == [127, 128]


@pytest.mark.parametrize("bound,err", [(5, errno.ENODATA), (4095, errno.ENODATA),
                                       (4096, errno.EINVAL), (2**32 - 1, errno.EINVAL)])
def test_bounded_low_contrast_and_invalid_bounds(lib, bound, err):
    raw = Pixels(*([2000, 2035] * 2560))
    bg = Pixels(*([2010] * len(raw)))
    out = (c.c_uint8 * len(raw))(*([42] * len(raw)))
    assert lib.gx_correct_bounded(raw, bg, len(raw), out, len(out), bound) == -err
    assert set(out) == {42}


def test_reference_and_span_against_sorted_pixels(lib):
    import random
    rng = random.Random(3268)
    frames = [Pixels(*(rng.randrange(4096) for _ in range(5120))) for _ in range(4)]
    ref = Pixels()
    n = len(ref)
    assert lib.gx_reference_median(*frames[:3], n, ref, n) == 0
    assert list(ref) == [sorted(values)[1] for values in zip(*frames[:3])]
    delta = sorted(x - y for x, y in zip(frames[3], ref))
    assert lib.gx_contact_span(frames[3], ref, n) == delta[-1 - n // 10] - delta[n // 10]


@pytest.mark.parametrize("bad", [0, 1, 2])
def test_reference_atomic_failure(lib, bad):
    frames = [Pixels(), Pixels(), Pixels()]
    out = Pixels(*([111] * 5120))
    n = len(out)
    frames[bad][-1] = 4096
    assert lib.gx_reference_median(*frames, n, out, n) == -errno.ERANGE
    assert lib.gx_reference_median(*frames, n, out, n - 1) == -errno.ENOSPC
    assert lib.gx_reference_median(*frames, n - 1, out, n) == -errno.EINVAL
    assert set(out) == {111}
    assert lib.gx_contact_span(frames[bad], out, n) == -errno.ERANGE
    assert lib.gx_contact_span(out, frames[bad], n) == -errno.ERANGE
    assert lib.gx_contact_span(None, out, n) == -errno.EINVAL
    assert lib.gx_contact_span(out, out, n - 1) == -errno.EINVAL


def test_contact_span_drift_and_trim_limit(lib):
    ref = Pixels(*([2000] * 5120))
    raw = Pixels(*([2120] * 5120))
    assert lib.gx_contact_span(raw, ref, len(raw)) == 0
    raw[:512] = [4095] * 512
    assert lib.gx_contact_span(raw, ref, len(raw)) == 0
    raw[512] = 4095
    assert lib.gx_contact_span(raw, ref, len(raw)) == 1975
    raw[::2] = [0] * 2560
    ref[::2] = [4095] * 2560
    raw[1::2] = [4095] * 2560
    ref[1::2] = [0] * 2560
    assert lib.gx_contact_span(raw, ref, len(raw)) == 8190


@pytest.mark.parametrize("fault", ["ok", "short", "extra", "small-output"])
def test_gram_108x88(lib, fault):
    # Row boundaries and pixel order are visible even across the old padding.
    values = [(row * 113 + col * 29) % 4096 for row in range(88) for col in range(108)]
    packed = bytearray()
    for i in range(0, len(values), 4):
        a, b, x, y = values[i:i+4]
        packed.extend([(b % 16) * 16 + a // 256, a % 256, x % 256, b // 16,
                       y // 16, (y % 16) * 16 + x // 256])
    data = bytes(packed) + b"tail"
    assert len(data) == 14260
    state = Capture()
    assert lib.gx_finger_down(state, 2) == 0
    out = (c.c_uint16 * len(values))(*([0xbeef] * len(values)))
    if fault == "short":
        data = data[:-1]
    if fault == "extra":
        data += b"!"
    assert lib.gx_capture_feed(state, data[:161], 161) == 0
    rc = lib.gx_capture_feed(state, data[161:], len(data) - 161)
    if fault == "extra":
        assert rc == -errno.EMSGSIZE
    else:
        assert rc == 0
        cap = 5120 if fault == "small-output" else len(out)
        rc = lib.gx_capture_finish(state, out, cap)
        assert rc == {"short": -errno.EMSGSIZE, "small-output": -errno.ENOSPC, "ok": 0}[fault]
    assert list(out) == (values if fault == "ok" else [0xbeef] * len(values))
    assert not any(state.frame)
    assert lib.gx_finger_up(state) == 0


def test_gram_last_rows_included_in_correction(lib):
    n = 108 * 88
    image = c.c_uint16 * n
    bg = image()
    raw = image(*([0] * 8000 + [500] * (n - 8000)))
    ref = image()
    assert lib.gx_reference_median(raw, bg, raw, n, ref, n) == 0
    assert list(ref) == list(raw)
    assert lib.gx_contact_span(raw, bg, n) == 500
    preview = (c.c_uint8 * n)()
    assert lib.gx_correct_preview(raw, bg, n, preview, n) == 0
    assert bytes(preview) == bytes(8000) + b"\xff" * (n - 8000)
