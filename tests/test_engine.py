import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from tickforge.engine import Breakout, Engine, Policy, Quote
from tickforge.replay import audit, demo, read_quotes


def book(seq, bid=100, size=5):
    return Quote(seq, bid, bid + 1, size, size)


class ExecutionTests(unittest.TestCase):
    def test_channel_excludes_current_quote(self):
        signal = Breakout(2)
        self.assertEqual(
            [signal(book(i, b)) for i, b in enumerate([9, 10, 11, 10, 8])], [0, 0, 3, 3, -3]
        )

    def test_later_book_only(self):
        run = Engine(lambda q: 1, Policy(wait=0))
        self.assertEqual(run.step(book(1)).position, 0)
        self.assertEqual(run.step(book(2, 105)).pnl, -1200)
        self.assertEqual(run.events[-1].price, 106)

    def test_partial_on_expiry_replaces_only_remainder(self):
        run = Engine(lambda q: 3, Policy(wait=2))
        run.step(book(0))
        run.step(book(1))
        run.step(book(2, 99, 1))
        self.assertEqual(
            [(e.kind, e.order, e.qty) for e in run.events],
            [("submit", 1, 3), ("fill", 1, 1), ("cancel_ack", 1, 2), ("submit", 2, 2)],
        )
        self.assertEqual(run.step(book(3, 104, 0)).position, 1)
        self.assertEqual(run.step(book(4, 104)).position, 3)
        audit(run)

    def test_signal_change_cancels_unfilled_open(self):
        run = Engine(lambda q: 2 if q.seq == 0 else 0)
        for q in (book(0), book(1), book(2, 90)):
            run.step(q)
        self.assertEqual([e.kind for e in run.events], ["submit", "cancel_ack"])

    def test_flat_before_changing_direction(self):
        run = Engine(lambda q: 2 if q.seq == 0 else -2, Policy(wait=0))
        self.assertEqual([run.step(book(i)).position for i in range(4)], [0, 2, 0, -2])
        self.assertEqual(run.step(book(4, 90)).pnl, 14800)
        audit(run)

    def test_stop_latches_through_zero_depth_and_recovery(self):
        run = Engine(lambda q: 3, Policy(wait=0, max_drawdown=5000))
        run.step(book(0))
        run.step(book(1))
        run.step(book(2, 95, 0))
        self.assertTrue(run.halted)
        self.assertEqual(run.position, 3)
        self.assertEqual(run.step(book(3, 110)).position, 0)
        self.assertEqual(run.step(book(4)).target, 0)
        self.assertIsNone(run.order)

    def test_invalid_target_goes_flat(self):
        run = Engine(lambda q: 1 if not q.seq else 4)
        run.step(book(0))
        self.assertEqual(run.step(book(1, 99)).position, 1)
        run.step(book(2, 98))
        self.assertEqual(run.position, 0)
        self.assertIn("reject", [e.kind for e in run.events])

    def test_bad_quotes_fail_before_match(self):
        run = Engine(lambda q: 1, Policy(wait=0))
        run.step(book(2))
        for seq in (1, 2):
            with self.assertRaises(ValueError):
                run.step(book(seq))
        self.assertEqual(run.position, 0)
        with self.assertRaises(ValueError):
            Quote(3, 100, 99, 1, 1)

    def test_audit_catches_corrupted_mark(self):
        run = Engine(lambda q: -1, Policy(wait=0))
        run.step(book(0))
        run.step(book(1))
        run.marks[1] = replace(run.marks[1], pnl=0)
        with self.assertRaisesRegex(ValueError, "mismatch at 1"):
            audit(run)

    def test_csv_reports_bad_line(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "book.csv"
            path.write_text("seq,bid,ask,bid_size,ask_size\n1,100,101,1,2\n2,99,,2,1\n")
            rows = read_quotes(path)
            self.assertEqual(next(rows), Quote(1, 100, 101, 1, 2))
            with self.assertRaisesRegex(ValueError, "line 3"):
                next(rows)

    def test_randomized_order_conservation(self):
        for seed in range(12):
            run = Engine(Breakout(8), Policy(wait=seed % 4))
            outstanding = {}
            for q in demo(seed):
                self.assertLessEqual(abs(run.step(q).position), 3)
            for e in run.events:
                if e.kind == "submit":
                    self.assertFalse(outstanding)
                    outstanding[e.order] = e.qty
                elif e.kind in ("fill", "cancel_ack"):
                    left = outstanding.pop(e.order)
                    self.assertGreater(left * e.qty, 0)
                    self.assertLessEqual(abs(e.qty), abs(left))
                    if left != e.qty:
                        self.assertEqual(e.kind, "fill")
                        outstanding[e.order] = left - e.qty
            self.assertEqual(outstanding, {run.order.id: run.order.remaining} if run.order else {})
            audit(run)
