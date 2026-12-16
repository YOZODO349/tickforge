"""Streaming paper exchange. Prices are ticks; money is in cents."""

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class Quote:
    seq: int
    bid: int
    ask: int
    bid_size: int
    ask_size: int

    def __post_init__(self):
        if any(type(x) is not int for x in vars(self).values()):
            raise ValueError("integer fields required")
        if min(self.seq, self.bid_size, self.ask_size) < 0 or not 0 < self.bid < self.ask:
            raise ValueError("invalid book")


@dataclass(frozen=True)
class Policy:
    tick_value: int = 1000
    fee: int = 200
    max_lots: int = 3
    max_drawdown: int = 200_000
    wait: int = 3

    def __post_init__(self):
        if any(type(x) is not int or x < 0 for x in vars(self).values()):
            raise ValueError("expected non-negative integers")
        if not self.tick_value or not self.max_lots or not self.max_drawdown:
            raise ValueError("tick value and risk limits must be positive")


class Breakout:
    """Hold the last breakout direction until the opposite channel breaks."""

    def __init__(self, window: int = 24, lots: int = 3):
        if window < 2 or lots < 1:
            raise ValueError("invalid channel parameters")
        self.history = deque(maxlen=window)
        self.lots = lots
        self.target = 0

    def __call__(self, q: Quote) -> int:
        mid2 = q.bid + q.ask
        if len(self.history) == self.history.maxlen:
            if mid2 > max(self.history):
                self.target = self.lots
            elif mid2 < min(self.history):
                self.target = -self.lots
        self.history.append(mid2)
        return self.target


@dataclass
class Order:
    id: int
    remaining: int  # signed lots
    limit: int | None
    age: int = 0


@dataclass(frozen=True)
class Event:
    seq: int
    kind: str
    order: int
    qty: int
    price: int | None


@dataclass(frozen=True)
class Mark:
    seq: int
    bid: int
    ask: int
    target: int
    position: int
    fees: int
    pnl: int
    drawdown: int


class Engine:
    def __init__(self, signal: Callable[[Quote], int], policy: Policy = Policy()):
        self.signal = signal
        self.policy = policy
        self.events: list[Event] = []
        self.marks: list[Mark] = []
        self.order: Order | None = None
        self.position = self.cash = self.fees = self.peak = self.serial = 0
        self.halted = False

    def _match(self, q: Quote, o: Order):
        o.age += 1
        side = 1 if o.remaining > 0 else -1
        price, size = (q.ask, q.ask_size) if side > 0 else (q.bid, q.bid_size)
        if not size or (o.limit is not None and side * (price - o.limit) > 0):
            return
        qty = side * min(size, abs(o.remaining))
        self.cash -= qty * price * self.policy.tick_value
        self.fees += abs(qty) * self.policy.fee
        self.position += qty
        o.remaining -= qty
        self.events.append(Event(q.seq, "fill", o.id, qty, price))
        if not o.remaining:
            self.order = None

    def step(self, q: Quote) -> Mark:
        if self.marks and q.seq <= self.marks[-1].seq:
            raise ValueError("duplicate or out-of-order quote")
        # Only orders placed before this snapshot can consume its liquidity.
        if self.order:
            self._match(q, self.order)
        exit_price = q.bid if self.position >= 0 else q.ask
        pnl = self.cash + self.position * exit_price * self.policy.tick_value - self.fees
        self.peak = max(self.peak, pnl)
        dd = self.peak - pnl
        if not self.halted and dd >= self.policy.max_drawdown:
            self.halted = True
            self.events.append(Event(q.seq, "halt", 0, self.position, None))
        target = 0 if self.halted else self.signal(q)
        rejected = type(target) is not int or abs(target) > self.policy.max_lots
        if rejected:
            self.events.append(Event(q.seq, "reject", 0, 0, None))
            target = 0

        # Flatten first. A new direction needs a subsequent flat confirmation.
        desired = 0 if target * self.position < 0 else target
        delta = desired - self.position
        aggressive = self.halted or rejected or self.policy.wait == 0
        if self.order:
            o = self.order
            expired = o.limit is not None and o.age >= self.policy.wait
            if o.remaining != delta or expired or (aggressive and o.limit is not None):
                # Cancellation is synchronous in this exchange model.
                self.events.append(Event(q.seq, "cancel_ack", o.id, o.remaining, o.limit))
                self.order = None
                aggressive |= expired and delta == o.remaining
        if delta and not self.order:
            limit = None if aggressive else (q.bid if delta > 0 else q.ask)
            self.serial += 1
            self.order = Order(self.serial, delta, limit)
            self.events.append(Event(q.seq, "submit", self.serial, delta, limit))
        mark = Mark(q.seq, q.bid, q.ask, target, self.position, self.fees, pnl, dd)
        self.marks.append(mark)
        return mark
