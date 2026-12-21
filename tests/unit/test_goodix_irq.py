import unittest
from types import SimpleNamespace

from tools.goodix_irq import wait_rising, IRQ_LINE


class FakeIRQ:
    def __init__(self, events, available=True):
        self.events = events
        self.available = available
        self.timeout = None

    def wait_edge_events(self, timeout=None):
        self.timeout = timeout
        return self.available

    def read_edge_events(self, max_events=1):
        return self.events[:max_events]


class TestGoodixIRQ(unittest.TestCase):

    def test_rising_event(self):
        event = SimpleNamespace(
            line_offset=IRQ_LINE,
            timestamp_ns=123456789,
        )

        irq = FakeIRQ([event])
        result = wait_rising(irq, timeout=0.5)

        self.assertIs(result, event)
        self.assertGreater(irq.timeout, 0)
        self.assertLessEqual(irq.timeout, 0.5)

    def test_timeout(self):
        irq = FakeIRQ([], available=False)

        with self.assertRaises(TimeoutError):
            wait_rising(irq, timeout=0.1)

    def test_wrong_gpio(self):
        event = SimpleNamespace(
            line_offset=49,
            timestamp_ns=123456789,
        )

        irq = FakeIRQ([event])

        with self.assertRaises(RuntimeError):
            wait_rising(irq)

    def test_missing_event(self):
        irq = FakeIRQ([], available=True)

        with self.assertRaises(RuntimeError):
            wait_rising(irq)


if __name__ == "__main__":
    unittest.main()
