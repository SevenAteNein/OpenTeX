"""Operational transformation of plain text, for editing one document together.

An operation is a list of steps over the whole text: ``n > 0`` keeps n characters,
``n < 0`` deletes n characters, and a string inserts it. Positions count Unicode
code points. `transform` lets two operations made on the same text be applied in
either order with the same result.
"""

from __future__ import annotations

Op = list  # of int | str


class OpError(ValueError):
    """The operation does not fit the text, or is malformed."""


def _push(op: Op, step) -> None:
    if not step:
        return
    if op and isinstance(step, str):
        if isinstance(op[-1], str):
            op[-1] += step
            return
        if op[-1] < 0:  # canonical order: insert before delete
            if len(op) > 1 and isinstance(op[-2], str):
                op[-2] += step
            else:
                op.insert(-1, step)
            return
    elif op and isinstance(op[-1], int) and (op[-1] > 0) == (step > 0):
        op[-1] += step
        return
    op.append(step)


def check(op) -> Op:
    if not isinstance(op, list) or any(type(s) not in (int, str) or not s for s in op):
        raise OpError("malformed operation")
    return op


def base_len(op: Op) -> int:
    return sum(abs(s) for s in op if isinstance(s, int))


def alike(old: str, new: str) -> tuple[int, int]:
    """How many characters are the same at the beginning, and how many of the others at the end. In strides, as a document can have
    millions."""
    limit = min(len(old), len(new))
    a, step = 0, 1 << 16
    while step:
        while a + step <= limit and old[a : a + step] == new[a : a + step]:
            a += step
        step >>= 2
    b, step, m, n = 0, 1 << 16, len(old), len(new)
    while step:
        while b + step <= limit - a and old[m - b - step : m - b] == new[n - b - step : n - b]:
            b += step
        step >>= 2
    return a, b


def diff(old: str, new: str) -> Op | None:
    """The operation from `old` to `new` as one replaced span; None if they are equal."""
    if old == new:
        return None
    a, b = alike(old, new)
    op: Op = []
    _push(op, a)
    _push(op, new[a : len(new) - b])
    _push(op, -(len(old) - a - b))
    _push(op, b)
    return op


def apply(op: Op, text: str) -> str:
    if base_len(op) != len(text):
        raise OpError("the operation does not fit the text")
    out, i = [], 0
    for s in op:
        if isinstance(s, str):
            out.append(s)
        elif s > 0:
            out.append(text[i : i + s])
            i += s
        else:
            i -= s
    return "".join(out)


def inverse(op: Op, text: str) -> Op:
    """The operation that takes `op`, made on `text`, back."""
    out: Op = []
    i = 0
    for s in op:
        if isinstance(s, str):
            _push(out, -len(s))
        elif s > 0:
            _push(out, s)
            i += s
        else:
            _push(out, text[i : i - s])
            i -= s
    return out


class _Reader:
    """Hands out an operation's steps in pieces."""

    def __init__(self, op: Op):
        self.op, self.i = op, 0
        self.cur = op[0] if op else None

    def take(self, n: int | None = None):
        cur = self.cur
        if n is None or isinstance(cur, str) or abs(cur) == n:
            self.i += 1
            self.cur = self.op[self.i] if self.i < len(self.op) else None
            return cur
        part = n if cur > 0 else -n
        self.cur = cur - part
        return part


def compose(a: Op, b: Op) -> Op:
    """One operation that does `a` and then `b`."""
    out: Op = []
    x, y = _Reader(a), _Reader(b)
    while x.cur is not None or y.cur is not None:
        if isinstance(x.cur, int) and x.cur < 0:
            _push(out, x.take())
            continue
        if isinstance(y.cur, str):
            _push(out, y.take())
            continue
        if x.cur is None or y.cur is None:
            raise OpError("the operations do not follow each other")
        if isinstance(x.cur, str):
            n = min(len(x.cur), abs(y.cur))
            piece, rest = x.cur[:n], x.cur[n:]
            if rest:
                x.cur = rest
            else:
                x.take()
            if y.take(n) > 0:
                _push(out, piece)
        else:
            n = min(x.cur, abs(y.cur))
            x.take(n)
            _push(out, y.take(n))
    return out


def transform(a: Op, b: Op) -> tuple[Op, Op]:
    """(a', b') such that applying a then b' equals applying b then a'.

    Where both insert at the same place, `a`'s text comes first.
    """
    a2: Op = []
    b2: Op = []
    x, y = _Reader(a), _Reader(b)
    while x.cur is not None or y.cur is not None:
        if isinstance(x.cur, str):
            s = x.take()
            _push(a2, s)
            _push(b2, len(s))
            continue
        if isinstance(y.cur, str):
            s = y.take()
            _push(a2, len(s))
            _push(b2, s)
            continue
        if x.cur is None or y.cur is None:
            raise OpError("the operations are not for the same text")
        n = min(abs(x.cur), abs(y.cur))
        p, q = x.take(n), y.take(n)
        if p > 0 and q > 0:
            _push(a2, n)
            _push(b2, n)
        elif p < 0 < q:
            _push(a2, -n)
        elif q < 0 < p:
            _push(b2, -n)
    return a2, b2


def move(pos: int, op: Op) -> int:
    """Where a caret at `pos` ends up after `op`."""
    i = new = 0
    for s in op:
        if isinstance(s, str):
            new += len(s)
        elif s > 0:
            if i + s > pos:
                return new + pos - i
            i += s
            new += s
        else:
            if i - s > pos:
                return new
            i -= s
    return new
