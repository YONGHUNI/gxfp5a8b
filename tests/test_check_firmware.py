"""Exercise binding rollback against a temporary sysfs tree only."""

from unittest.mock import Mock

import pytest

from tools import check_firmware as probe


@pytest.fixture
def tree(tmp_path, monkeypatch):
    dev = tmp_path / "devices" / probe.DEVICE
    driver = tmp_path / "drivers/spidev"
    module = tmp_path / "module"
    dev.mkdir(parents=True)
    driver.mkdir(parents=True)
    (driver / "module").symlink_to(module)
    override = dev / "driver_override"
    override.write_text("\n")
    monkeypatch.setattr(probe, "SPI", tmp_path)
    monkeypatch.setattr(probe, "MODULE", module)
    monkeypatch.setattr(probe, "verify_node", Mock())

    def module_action(args, check):
        assert check and args[-1] == "spidev"
        if args[0].name == "modprobe":
            module.mkdir()
        else:
            assert args[0].name == "rmmod"
            assert not (dev / "driver").is_symlink()
            assert override.read_text() == "\n"
            module.rmdir()

    def write(path, value):
        if path == override:
            override.write_text(value + "\n")
        elif path == driver / "bind":
            assert value == probe.DEVICE and override.read_text() == "spidev\n"
            (dev / "driver").symlink_to(driver)
            (driver / value).symlink_to(dev)
        else:
            assert path == driver / "unbind" and value == probe.DEVICE
            (driver / value).unlink()
            (dev / "driver").unlink()

    monkeypatch.setattr(probe.subprocess, "run", Mock(side_effect=module_action))
    monkeypatch.setattr(probe, "write_attr", Mock(side_effect=write))
    return dev


@pytest.mark.parametrize("preloaded", [False, True])
def test_restores_after_success(tree, preloaded):
    if preloaded:
        probe.MODULE.mkdir()
    with probe.temporary_binding():
        assert (tree / "driver").is_symlink()
    assert not (tree / "driver").is_symlink()
    assert (tree / "driver_override").read_text() == "\n"
    assert probe.MODULE.exists() == preloaded


@pytest.mark.parametrize("failure", ["bind", "node", "irq"])
def test_restores_on_failure(tree, failure):
    if failure == "bind":
        write = probe.write_attr.side_effect

        def fail_bind(path, value):
            if path.name == "bind":
                raise OSError("bind")
            write(path, value)

        probe.write_attr.side_effect = fail_bind
    if failure == "node":
        probe.verify_node.side_effect = TimeoutError("node")
    with pytest.raises(OSError, match=failure):
        with probe.temporary_binding():
            raise TimeoutError("irq")
    assert not (tree / "driver").is_symlink()
    assert (tree / "driver_override").read_text() == "\n"
    assert not probe.MODULE.exists()


def test_refuses_existing_override(tree):
    (tree / "driver_override").write_text("other\n")
    with pytest.raises(RuntimeError, match="Existing"):
        with probe.temporary_binding():
            pytest.fail("Unexpected bind")
    probe.write_attr.assert_not_called()
    probe.subprocess.run.assert_not_called()


def test_full_init_requires_exact_opt_in():
    route = ["--gpio-chip", "/dev/gpiochip0", "--irq-line", "48"]
    assert probe.sensor_args([]) == ["--firmware-only", *route]
    assert probe.sensor_args(["--full-init"]) == route
    with pytest.raises(SystemExit) as error:
        probe.sensor_args(["--full"])
    assert error.value.code == 2


@pytest.mark.parametrize("stage", ["reset", "otp", "hello"])
def test_full_init_failure_unwinds_binding(tree, monkeypatch, stage):
    run = Mock(side_effect=RuntimeError(stage))
    monkeypatch.setattr(probe.sensor, "main", run)
    with pytest.raises(RuntimeError, match=stage):
        with probe.temporary_binding():
            probe.sensor.main(probe.sensor_args(["--client-hello" if stage == "hello" else "--full-init"]))
    run.assert_called_once()
    assert not (tree / "driver").is_symlink()
    assert (tree / "driver_override").read_text() == "\n"
    assert not probe.MODULE.exists()


@pytest.mark.parametrize("extra", ["--full-init", "--client-hello"])
def test_c_probe_excludes_other_modes(extra):
    with pytest.raises(SystemExit):
        probe.sensor_args(["--c-firmware", extra])


@pytest.mark.parametrize("result", [0, -110, -16])
def test_c_entry_once_and_restore(tree, monkeypatch, result):
    entry = Mock(return_value=result)
    library = Mock()
    library.gx_firmware_once = entry
    monkeypatch.setattr(probe.ctypes, "CDLL", Mock(return_value=library))
    monkeypatch.setattr(probe.sys, "argv", ["check_firmware.py", "--c-firmware"])
    monkeypatch.setattr(probe.os, "geteuid", lambda: 0)
    monkeypatch.setattr(probe, "check_hardware", Mock())
    monkeypatch.setattr(probe.signal, "signal", Mock())
    monkeypatch.setattr(probe.signal, "pthread_sigmask", Mock())
    monkeypatch.setattr(probe.sensor, "main", Mock())
    if result:
        with pytest.raises(OSError) as exc:
            probe.main()
        assert exc.value.errno == -result
    else:
        probe.main()
    probe.check_hardware.assert_called_once()
    probe.verify_node.assert_called_once()
    entry.assert_called_once_with(b"/dev/spidev1.0", b"/dev/gpiochip0", 48)
    probe.sensor.main.assert_not_called()
    assert not (tree / "driver").is_symlink()
    assert (tree / "driver_override").read_text() == "\n"
    assert not probe.MODULE.exists()


@pytest.mark.parametrize("failure", [None, "timeout", "exit", "interrupt"])
def test_chip_worker_failure_restores_binding(tree, monkeypatch, failure):
    worker = tree.parent / "driver/.build/gx-chip"
    worker.parent.mkdir(parents=True)
    worker.touch(mode=0o700)
    monkeypatch.setattr(probe.sensor, "ROOT", tree.parent)
    module_action = probe.subprocess.run.side_effect
    calls = []

    def dispatch(args, check, timeout=None):
        if args[0] != worker:
            return module_action(args, check)
        assert check and timeout == 12
        assert (tree / "driver").is_symlink()
        calls.append(args)
        if failure == "timeout":
            raise probe.subprocess.TimeoutExpired(args, timeout)
        if failure == "exit":
            raise probe.subprocess.CalledProcessError(1, args)
        if failure == "interrupt":
            raise KeyboardInterrupt()

    probe.subprocess.run.side_effect = dispatch
    run = probe.load_c_chip()
    if failure:
        with pytest.raises((probe.subprocess.SubprocessError, KeyboardInterrupt)):
            with probe.temporary_binding():
                run()
    else:
        with probe.temporary_binding():
            run()
    assert calls == [[worker, "--verified-reset-once"]]
    assert not (tree / "driver").is_symlink()
    assert (tree / "driver_override").read_text() == "\n"
    assert not probe.MODULE.exists()


def test_chip_mode_is_explicit_and_exclusive():
    assert probe.sensor_args(["--c-chip"]) == ["--c-chip"]
    for argv in (["--c-ch"], ["--c-chip", "--full-init"],
                 ["--c-chip", "--client-hello"], ["--c-chip", "--c-firmware"]):
        with pytest.raises(SystemExit):
            probe.sensor_args(argv)
