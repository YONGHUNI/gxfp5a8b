import unittest
from unittest.mock import patch
from types import SimpleNamespace

from tools.goodix_irq import wait_rising


class QueueIRQ:
    def __init__(self, timestamps):
        self.events = [
            SimpleNamespace(
                line_offset=48,
                timestamp_ns=t,
            )
            for t in timestamps
        ]

    def wait_edge_events(self, timeout=None):
        return bool(self.events)

    def read_edge_events(self, max_events=1):
        return [self.events.pop(0)]


class TestIRQFreshness(unittest.TestCase):

    def test_stale_event_is_discarded(self):
        irq = QueueIRQ([100, 200, 300])

        event = wait_rising(
            irq,
            timeout=1.0,
            not_before_ns=250,
        )

        self.assertEqual(event.timestamp_ns, 300)
        self.assertEqual(len(irq.events), 0)

    def test_only_stale_events(self):
        irq = QueueIRQ([100, 200])

        with self.assertRaises(TimeoutError):
            wait_rising(
                irq,
                timeout=1.0,
                not_before_ns=300,
            )

    def test_stale_events_do_not_extend_deadline(self):
        irq = QueueIRQ([100, 200, 300])
        with patch("time.monotonic", side_effect=[0, 0.25, 0.75, 1]):
            with self.assertRaises(TimeoutError):
                wait_rising(irq, timeout=1, not_before_ns=300)
        self.assertEqual([e.timestamp_ns for e in irq.events], [300])

    def test_event_at_boundary(self):
        irq = QueueIRQ([300])

        event = wait_rising(
            irq,
            timeout=1.0,
            not_before_ns=300,
        )

        self.assertEqual(event.timestamp_ns, 300)


if __name__ == "__main__":
    unittest.main()
