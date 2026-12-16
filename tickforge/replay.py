"""Reproducible quote streams, accounting checks and exports."""

import csv
import random
from dataclasses import astuple, fields
from pathlib import Path

from .engine import Engine, Event, Mark, Quote


def demo(seed: int = 42, count: int = 720, *, trending: bool = True):
    rng = random.Random(seed)
    bid = 3500
    for seq in range(count):
        drift = (1, 0, -1, 0, 1, -1)[seq * 6 // count]
        bid += rng.randint(-2, 2) + (drift if trending else 0)
        yield Quote(seq, bid, bid + rng.choice((1, 1, 2)), rng.randrange(5), rng.randrange(5))


def read_quotes(path: Path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = csv.reader(f)
        header = [field.name for field in fields(Quote)]
        if next(rows, None) != header:
            raise ValueError(f"expected {','.join(header)}")
        for row in rows:
            try:
                yield Quote(*map(int, row))
            except (ValueError, TypeError) as exc:
                raise ValueError(f"invalid quote at line {rows.line_num}") from exc


def audit(run: Engine):
    """Rebuild P&L from price changes and execution shortfall, not cash flows."""
    events = iter(run.events)
    event = next(events, None)
    pos = fees = pnl = last = 0
    for m in run.marks:
        fills = []
        while event and event.seq == m.seq:
            if event.kind == "fill":
                fills.append(event)
            event = next(events, None)
        new_pos = pos + sum(e.qty for e in fills)
        mark = m.bid if new_pos >= 0 else m.ask
        pnl += pos * (mark - last) * run.policy.tick_value
        for e in fills:
            pnl += e.qty * (mark - e.price) * run.policy.tick_value
            fees += abs(e.qty) * run.policy.fee
        if (new_pos, fees, pnl - fees) != (m.position, m.fees, m.pnl):
            raise ValueError(f"ledger mismatch at {m.seq}")
        pos, last = new_pos, mark
    if event:
        raise ValueError("events outside replay")


def export(run: Engine, directory: Path):
    directory.mkdir(parents=True, exist_ok=True)
    for model, rows in [(Mark, run.marks), (Event, run.events)]:
        path = directory / f"{model.__name__.lower()}s.csv"
        with path.open("x", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(field.name for field in fields(model))
            writer.writerows(map(astuple, rows))
