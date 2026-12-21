import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tools.goodix_protocol import MilanFrame
from tools.goodix_session import exchange_two_irq


class FakeSPI:
    def __init__(self):
        self.sent = []

    def duplex(self, data):
        self.sent.append(data)


class TestGoodixSession(unittest.TestCase):

    def setUp(self):
        self.spi = FakeSPI()
        self.irq = object()
        self.request = bytes.fromhex("F0 3D 00 00")
        self.ack = MilanFrame(0xB0, bytes.fromhex("A6 01"))
        self.response = MilanFrame(0xA6, bytes(32))
        self.events = [
            SimpleNamespace(timestamp_ns=1_001_000_000),
            SimpleNamespace(timestamp_ns=1_051_000_000),
        ]

    def test_success(self):
        with (
            patch(
                "tools.goodix_session.time.monotonic_ns",
                return_value=1_000_000_000,
            ),
            patch(
                "tools.goodix_session.wait_rising",
                side_effect=self.events,
            ) as wait,
            patch(
                "tools.goodix_session.receive_frame",
                side_effect=[self.ack, self.response],
            ),
        ):
            frame, status, elapsed = exchange_two_irq(
                self.spi, self.irq, self.request, 0xA6
            )

        self.assertIs(frame, self.response)
        self.assertEqual(status, 0x01)
        self.assertEqual(elapsed, 50.0)
        self.assertEqual(self.spi.sent, [self.request])

        self.assertEqual(
            wait.call_args_list[0].kwargs["not_before_ns"],
            1_000_000_000,
        )
        self.assertEqual(
            wait.call_args_list[1].kwargs["not_before_ns"],
            1_001_000_001,
        )

    def test_rejected_ack(self):
        rejected = MilanFrame(0xB0, bytes.fromhex("A6 00"))

        with (
            patch(
                "tools.goodix_session.wait_rising",
                return_value=self.events[0],
            ),
            patch(
                "tools.goodix_session.receive_frame",
                return_value=rejected,
            ),
        ):
            with self.assertRaises(RuntimeError):
                exchange_two_irq(
                    self.spi, self.irq, self.request, 0xA6
                )

    def test_wrong_response_command(self):
        wrong = MilanFrame(0x82, bytes(4))

        with (
            patch(
                "tools.goodix_session.wait_rising",
                side_effect=self.events,
            ),
            patch(
                "tools.goodix_session.receive_frame",
                side_effect=[self.ack, wrong],
            ),
        ):
            with self.assertRaises(RuntimeError):
                exchange_two_irq(
                    self.spi, self.irq, self.request, 0xA6
                )

    def test_invalid_timeout_prevents_spi_write(self):
        for field in ("ack_timeout", "response_timeout"):
            for value in (0, -1, float("nan"), float("inf")):
                with self.subTest(field=field, value=value):
                    spi = FakeSPI()
                    with self.assertRaises(ValueError):
                        exchange_two_irq(
                            spi, self.irq, self.request, 0xA6,
                            **{field: value},
                        )
                    self.assertEqual(spi.sent, [])

    def test_irq_timeout(self):
        with patch(
            "tools.goodix_session.wait_rising",
            side_effect=TimeoutError("IRQ timeout"),
        ):
            with self.assertRaises(TimeoutError):
                exchange_two_irq(
                    self.spi, self.irq, self.request, 0xA6
                )


if __name__ == "__main__":
    unittest.main()
