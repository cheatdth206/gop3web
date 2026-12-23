import unittest
from types import SimpleNamespace

import models


class OrderStateTests(unittest.TestCase):
    def test_batches(self):
        for states, expected, paid in [
            ("", "PENDING", False),
            ("CANCELLED CANCELED", "CANCELLED", False),
            ("REFUNDED REFUNDED", "REFUNDED", False),
            ("EXPIRED EXPIRED", "EXPIRED", False),
            ("DONE CANCELLED", "PARTIAL", False),
            ("COMPLETED PENDING", "PARTIAL", False),
            ("PAID WAITING_PAYMENT", "PARTIAL", False),
            ("PAID COMPLETED", "PAID", True),
            ("DONE COMPLETED SUCCESS", "COMPLETED", True),
            ("PROCESSING PAID", "PROCESSING", True),
            ("PENDING PENDING", "PENDING", False),
        ]:
            with self.subTest(states=states):
                items = [SimpleNamespace(status=s) for s in states.split()]
                self.assertEqual(models.compute_batch_aggregate_status(items), expected)
                self.assertEqual(models.batch_payment_confirmed(items), paid)

    def test_payment(self):
        for status in ("REFUNDED", "CANCELLED", "UNPAID", "EXPIRED"):
            self.assertFalse(models._is_order_paid_status(status, True))
        self.assertTrue(models._is_order_paid_status("DISPATCHING", True))
        self.assertFalse(models._is_order_paid_status("DISPATCHING", None))

    def test_tracking(self):
        for status, qty, remains, expected in [
            ("PENDING", 1, 0, (0, 1, 0)),
            ("WAITING_PAYMENT", 3, 0, (0, 3, 0)),
            ("PARTIAL_PAID", 100, 0, (0, 100, 0)),
            ("PROCESSING", 100, 60, (40, 60, 40)),
            ("COMPLETED", 100, 0, (100, 0, 100)),
        ]:
            with self.subTest(status=status):
                result = models.compute_public_order_tracking_state(
                    dict(status=status, quantity=qty, remains=remains, service_type="chungsuc")
                )
                self.assertEqual(tuple(result[k] for k in (
                    "actual_delivered", "actual_remains", "buff_percent"
                )), expected)
