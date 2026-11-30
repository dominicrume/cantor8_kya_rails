"""Did the accepted spending stay inside the policy sealed as entry one?

verify() proves nothing was EDITED. It never adds up the amounts, so a chain
that accepted 60 and then 60 under a cap of 100 passes it. check_cap replays
the ACCEPTED entries against the policy text in entry one, using the same
rules, in the same order, as Policy.check, and answers in three states:

    WITHIN THE CAP   every accepted entry fits the sealed policy
    VIOLATION        the first entry that does not, named by its number
    CANNOT CHECK     no readable policy, an outcome it cannot count, an
                     unreadable time where one is needed, or a chain that
                     does not verify

This is SPEC.md section 6h, and it is written to be re-implemented: the
grammar is strict and the arithmetic is exact, so Python, JavaScript and Go give
the same answer on tests/cap_vectors.json. Where this file and a vector
disagree, the vector wins.

WHAT THIS PROVES: the LOG is consistent with the policy. It does NOT prove that
money moved, or did not move. The ledger is the enforcer; this lets a stranger
holding only the receipts see whether the operator's own record contradicts the
operator's own cap.

LIMITS, stated so a reader does not find them first:
  * A payee whose name contains a comma, or the text "; note=", cannot be told
    apart from the policy's own separators. Such a policy reads as CANNOT CHECK
    or as a wider allow-list than was meant.
  * Times are read at one-second resolution. The rolling window can differ
    from the live one by at most a second, in the agent's favour.
  * An outcome other than ACCEPTED, REFUSED or POLICY is CANNOT CHECK, never
    skipped: skipping would let a spend be relabelled out of the count.
  * A number is at most 64 characters, an exponent is not a number, and a time
    before 1970 is unreadable. A live Policy given such a value reads as
    CANNOT CHECK or VIOLATION here, which is the safe direction.
"""
from __future__ import annotations

import calendar
import datetime
import re
import time
from typing import Any, Mapping, NamedTuple, Sequence, Tuple

from . import verify

__all__ = ["check_cap", "WITHIN_CAP", "VIOLATION", "CANNOT_CHECK"]

WITHIN_CAP = "WITHIN THE CAP"
VIOLATION = "VIOLATION"
CANNOT_CHECK = "CANNOT CHECK"

POLICY, ACCEPTED, REFUSED = "POLICY", "ACCEPTED", "REFUSED"
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
MAX_NUMBER = 64                       # characters; also keeps int() far from its digit limit
Verdict = Tuple[str, str]       # typing.Tuple, not tuple[...]: this line runs at import, and 3.8 cannot subscript tuple

_AMOUNT = re.compile(r"-?[0-9]+(\.[0-9]+)?")
_CAP = re.compile(r"cap=([0-9]+(?:\.[0-9]+)?) ([^ ]+)")
_PERIOD = re.compile(r"period=([0-9]{1,9})s")
_TIME = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})Z")


class _Dec(NamedTuple):
    """A decimal as whole units and a count of places: 1.10 is (110, 2). Exact."""
    units: int
    scale: int


class _Rules(NamedTuple):
    cap: _Dec
    currency: str
    allow: frozenset[str]
    period: int
    expires: str


class _Run:
    """The budget as it stands while the chain is replayed."""

    def __init__(self, start: int | None) -> None:
        self.spent = _Dec(0, 0)
        self.start = start


# ---------------------------------------------------------------- numbers
def _dec(value: Any) -> _Dec | None:
    if not isinstance(value, str) or len(value) > MAX_NUMBER or not _AMOUNT.fullmatch(value):
        return None
    whole, _, frac = value.partition(".")
    return _Dec(int(whole + frac), len(frac))


def _align(a: _Dec, b: _Dec) -> tuple[int, int, int]:
    scale = max(a.scale, b.scale)
    return a.units * 10 ** (scale - a.scale), b.units * 10 ** (scale - b.scale), scale


def _plus(a: _Dec, b: _Dec) -> _Dec:
    x, y, scale = _align(a, b)
    return _Dec(x + y, scale)


def _greater(a: _Dec, b: _Dec) -> bool:
    x, y, _ = _align(a, b)
    return x > y


def _show(d: _Dec) -> str:
    digits = str(abs(d.units)).rjust(d.scale + 1, "0")
    cut = len(digits) - d.scale
    return ("-" if d.units < 0 else "") + digits[:cut] + ("." + digits[cut:] if d.scale else "")


# ---------------------------------------------------------------- times
def _epoch(value: Any) -> int | None:
    """Seconds since 1970 for exactly YYYY-MM-DDTHH:MM:SSZ, else None."""
    found = _TIME.fullmatch(value) if isinstance(value, str) else None
    if found is None:
        return None
    year, month, day, hour, minute, second = (int(g) for g in found.groups())
    try:
        stamp = datetime.datetime(year, month, day, hour, minute, second, tzinfo=datetime.timezone.utc)
    except ValueError:
        return None
    seconds = calendar.timegm(stamp.utctimetuple())
    return seconds if seconds >= 0 else None


# ---------------------------------------------------------------- the policy
def _extras(parts: list[str]) -> tuple[int, str] | None:
    """period=Ns and expires=T, in any order, each at most once, and nothing else."""
    period: int | None = None
    expires: str | None = None
    for part in parts:
        found = _PERIOD.fullmatch(part)
        if found and period is None:
            period = int(found.group(1))
        elif part.startswith("expires=") and expires is None:
            expires = part[8:]
        else:
            return None
    return period or 0, expires or ""


def _allow(part: str) -> frozenset[str] | None:
    if not (part.startswith("allow=[") and part.endswith("]")):
        return None
    return frozenset(part[7:-1].split(","))


def _parse_rules(text: str) -> _Rules | None:
    """Policy.as_text() read back. Everything from "; note=" on is the note and
    is never read as a rule, so a note cannot raise the cap."""
    if not text.isascii():
        return None
    parts = text.split("; note=", 1)[0].split("; ")
    money = _CAP.fullmatch(parts[0])
    cap = _dec(money.group(1)) if money else None
    allow = _allow(parts[1]) if len(parts) > 1 else None
    extras = _extras(parts[2:])
    if money is None or cap is None or allow is None or extras is None:
        return None
    return _Rules(cap, money.group(2), allow, extras[0], extras[1])


def _rules_of(receipts: Sequence[Any]) -> tuple[_Rules | None, str]:
    first = receipts[0] if receipts else None
    if not isinstance(first, Mapping) or first.get("outcome") != POLICY:
        return None, "entry 1 is not a policy, so there is nothing to check the spending against"
    text = first.get("rule")
    rules = _parse_rules(text) if isinstance(text, str) else None
    if rules is None:
        return None, "the policy in entry 1 could not be read"
    return rules, ""


# ---------------------------------------------------------------- replaying
def _roll(rules: _Rules, run: _Run, now: int | None) -> None:
    """A new period starts the budget again, as Policy._roll does."""
    if rules.period and now is not None and run.start is not None:
        if now - run.start >= rules.period:
            run.start, run.spent = now, _Dec(0, 0)


def _field_breach(rules: _Rules, r: Mapping[str, Any], value: _Dec) -> str:
    """The rules about the entry on its own: currency, sign, payee."""
    if r.get("currency") != rules.currency:
        return "the currency %r is not the policy's %s" % (r.get("currency"), rules.currency)
    if value.units <= 0:
        return "the amount %s is not positive" % _show(value)
    payee = r.get("payee")
    if not isinstance(payee, str) or payee not in rules.allow:
        return "payee %r is not on the allow-list" % (payee,)
    return ""


def _budget_breach(rules: _Rules, run: _Run, value: _Dec, now: int | None) -> str:
    """The rules about time and the running total: expiry, then the cap."""
    if rules.expires and now is not None and time.strftime(TIME_FORMAT, time.gmtime(now)) >= rules.expires:
        return "the mandate expired at %s" % rules.expires
    if _greater(_plus(run.spent, value), rules.cap):
        return "would exceed the cap: %s + %s > %s %s" % (
            _show(run.spent), _show(value), _show(rules.cap), rules.currency)
    return ""


def _breach(rules: _Rules, run: _Run, r: Mapping[str, Any], now: int | None) -> str:
    """Why this ACCEPTED entry contradicts the policy, or "" if it does not.
    The order is Policy.check's: positive, allow-list, expiry, cap."""
    value = _dec(r.get("amount"))
    if value is None:
        return "the amount %r is not a number" % (r.get("amount"),)
    return _field_breach(rules, r, value) or _budget_breach(rules, run, value, now)


def _step(rules: _Rules, run: _Run, place: int, r: Mapping[str, Any]) -> Verdict | None:
    """One entry. None means it is fine; a verdict means stop."""
    now = _epoch(r.get("at"))
    if (rules.period or rules.expires) and now is None:
        return CANNOT_CHECK, "entry %d has no readable time, and this policy needs one" % place
    outcome = r.get("outcome")
    if outcome not in (ACCEPTED, REFUSED):
        return CANNOT_CHECK, "entry %d has outcome %r, which this check does not know how to count" % (place, outcome)
    _roll(rules, run, now)
    if outcome == REFUSED:
        return None
    why = _breach(rules, run, r, now)
    if why:
        return VIOLATION, "entry %d: %s" % (place, why)
    run.spent = _plus(run.spent, _dec(r.get("amount")) or _Dec(0, 0))
    return None


def _replay(rules: _Rules, receipts: Sequence[Any]) -> Verdict:
    run = _Run(_epoch(receipts[0].get("at")))
    if rules.period and run.start is None:
        return CANNOT_CHECK, "entry 1 has no readable time, and this policy needs one"
    accepted = 0
    for place, r in enumerate(receipts[1:], start=2):
        verdict = _step(rules, run, place, r)
        if verdict:
            return verdict
        accepted += r.get("outcome") == ACCEPTED
    return WITHIN_CAP, ("%d accepted entries fit the policy in entry 1 (%s used of %s %s). "
                        "This shows the log agrees with the policy, not that money moved."
                        % (accepted, _show(run.spent), _show(rules.cap), rules.currency))


def check_cap(receipts: Sequence[Any]) -> Verdict:
    """(WITHIN THE CAP | VIOLATION | CANNOT CHECK, detail). Never raises."""
    ok, where = verify(receipts)
    if not ok:
        return CANNOT_CHECK, ("the chain does not verify (entry %s), so nothing in it can be "
                              "relied on, and a cap cannot be checked against it" % where)
    rules, why = _rules_of(receipts)
    if rules is None:
        return CANNOT_CHECK, why
    return _replay(rules, receipts)
