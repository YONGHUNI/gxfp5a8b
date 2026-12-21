"""Synthetic plaintext frames and explicit finger events, no device I/O."""
import ctypes as c
import errno
from pathlib import Path
import subprocess

import pytest


class Capture(c.Structure):
    _fields_ = [("phase", c.c_int), ("layout", c.c_int),
                ("used", c.c_size_t), ("frame", c.c_uint8 * 10573)]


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
    assert lib.gx_finger_down(state, 2) == -errno.EINVAL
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
