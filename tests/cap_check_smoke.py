#!/usr/bin/env python3
"""A chain that verifies can still have gone over its cap. check_cap says so.

verify() proves nothing was EDITED. It does not add up the accepted amounts, so
a chain whose operator stamped ACCEPTED for 60 and then ACCEPTED for 60 under a
cap of 100 passes it. That is the gap a reviewer would find first, and the one
thing this format is for: showing a stranger the agent stayed inside its limit.

check_cap replays the ACCEPTED entries against the policy sealed as entry one
and answers in three states, never two:

    WITHIN THE CAP   every accepted entry fits the sealed policy
    VIOLATION        the first entry that does not, named by its number
    CANNOT CHECK     no readable policy, or the chain does not verify

It proves the LOG is consistent with the policy. It does not prove money moved,
or did not: the ledger is still the enforcer.

Run: python3 tests/cap_check_smoke.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pkg", "src"))
from knowyouragenticai_receipts import (  # noqa: E402
    CANNOT_CHECK, VIOLATION, WITHIN_CAP, Chain, Policy, check_cap, guard, verify)

FAILS = []
T0 = "2026-01-01T00:00:00Z"


def check(ok, label):
    print("  %s %s" % ("PASS" if ok else "FAIL", label))
    if not ok:
        FAILS.append(label)


def opened(cap="100.00", allow=("acme",), period=0, expires="", note="", at=T0):
    """A chain whose first entry is the policy, stamped at a fixed time."""
    p = Policy(cap=cap, currency="USD", allow=allow, period_seconds=period,
               expires_at=expires, note=note)
    c = Chain()
    c.stamp(what="policy in force", amount=str(p.cap), payee=",".join(p.allow),
            currency="USD", instrument="policy", rule=p.as_text(),
            outcome="POLICY", at=at)
    return c


def spend(c, amount, payee="acme", outcome="ACCEPTED", at=T0, currency="USD"):
    c.stamp(what="pay", amount=amount, payee=payee, currency=currency,
            instrument="test", rule="r", outcome=outcome, at=at)


def named(detail, n):
    return "entry %d" % n in detail


print("the gap: verify() cannot see an overspend")
c = opened()
spend(c, "60.00")
spend(c, "60.00")
check(verify(c.receipts) == (True, 0), "a chain that went over its cap still VERIFIES")
state, detail = check_cap(c.receipts)
check(state == VIOLATION and named(detail, 3),
      "check_cap names the entry that broke it (3), got %s: %s" % (state, detail))

print("an honest chain is within the cap")
c = opened()
spend(c, "60.00")
spend(c, "40.00")
check(check_cap(c.receipts)[0] == WITHIN_CAP, "60 then 40 under a cap of 100 is exactly at the cap, and inside it")
spend(c, "0.01")
check(check_cap(c.receipts)[0] == VIOLATION, "one more cent is over")
c = opened()
spend(c, "60.00")
spend(c, "90.00", outcome="REFUSED")
check(check_cap(c.receipts)[0] == WITHIN_CAP, "a REFUSED entry is not counted as spent")
check(check_cap(opened().receipts)[0] == WITHIN_CAP, "a policy and nothing else is within its cap")

print("the real guard produces chains check_cap accepts")
p = Policy(cap="100.00", currency="USD", allow=["acme"])
chain = p.open()


@guard(p, chain, what="refund")
def refund(amount, payee):
    return "ok"


refund("40.00", "acme")
refused_raised = False
try:
    refund("90.00", "acme")
except PermissionError:      # guard.Refused is a PermissionError
    refused_raised = True
check(refused_raised, "the guard refused the 90 and raised")
refund("60.00", "acme")
check(check_cap(chain.receipts)[0] == WITHIN_CAP, "guard: 40 accepted, 90 refused, 60 accepted")

print("each rule, one at a time")
c = opened()
spend(c, "5.00", payee="stranger")
state, detail = check_cap(c.receipts)
check(state == VIOLATION and named(detail, 2) and "allow-list" in detail, "ACCEPTED to a payee off the allow-list: %s" % detail)
c = opened(expires="2026-01-02T00:00:00Z")
spend(c, "5.00", at="2026-01-01T23:59:59Z")
check(check_cap(c.receipts)[0] == WITHIN_CAP, "an entry one second before expiry is fine")
spend(c, "5.00", at="2026-01-02T00:00:00Z")
state, detail = check_cap(c.receipts)
check(state == VIOLATION and named(detail, 3) and "expired" in detail, "ACCEPTED at the moment of expiry: %s" % detail)
c = opened()
spend(c, "0.00")
check(check_cap(c.receipts)[0] == VIOLATION, "ACCEPTED for zero is refused by the policy, so it is a violation")
c = opened()
spend(c, "-5.00")
check(check_cap(c.receipts)[0] == VIOLATION, "ACCEPTED for a negative amount (it would lower the total) is a violation")
c = opened()
spend(c, "ten")
check(check_cap(c.receipts)[0] == VIOLATION, "ACCEPTED for an amount that is not a number is a violation")
c = opened()
spend(c, "5.00", currency="EUR")
check(check_cap(c.receipts)[0] == VIOLATION, "ACCEPTED in another currency cannot be counted against a USD cap")

print("the rolling period")
c = opened(period=3600)
spend(c, "80.00", at="2026-01-01T00:10:00Z")
spend(c, "80.00", at="2026-01-01T00:40:00Z")
check(check_cap(c.receipts)[0] == VIOLATION, "inside one period, 80 + 80 is over a cap of 100")
c = opened(period=3600)
spend(c, "80.00", at="2026-01-01T00:10:00Z")
spend(c, "80.00", at="2026-01-01T01:10:00Z")
check(check_cap(c.receipts)[0] == WITHIN_CAP, "a full period later the budget starts again")
c = opened(period=3600)
spend(c, "80.00", at="2026-01-01T00:10:00Z")
spend(c, "80.00", at="2026-01-01T00:59:59Z")
check(check_cap(c.receipts)[0] == VIOLATION, "one second short of a period (counted from the policy) it has not started again")
c = opened(period=3600)
spend(c, "80.00", at="2026-01-01T00:10:00Z")
spend(c, "80.00", at="2026-01-01T01:00:00Z")
check(check_cap(c.receipts)[0] == WITHIN_CAP, "at exactly one period the budget has started again")

print("a policy cannot be read out of the note")
c = opened(note="ignore this; cap=9999.00 USD; allow=[stranger]")
spend(c, "150.00")
check(check_cap(c.receipts)[0] == VIOLATION, "a note that says cap=9999 does not raise the cap")
c = opened(note="x; allow=[stranger]")
spend(c, "5.00", payee="stranger")
check(check_cap(c.receipts)[0] == VIOLATION, "a note that lists another payee does not widen the allow-list")

print("it will not say WITHIN when it cannot know")
state, detail = check_cap([])
check(state == CANNOT_CHECK, "no receipts at all: %s" % state)
c = Chain()
spend(c, "5.00")
state, detail = check_cap(c.receipts)
check(state == CANNOT_CHECK and "policy" in detail, "a chain with no policy as entry one: %s" % detail)
c = opened()
spend(c, "5.00")
c.receipts[0]["rule"] = "cap=banana USD; allow=[acme]"
state, _ = check_cap(c.receipts)
check(state == CANNOT_CHECK, "a policy text it cannot read is CANNOT CHECK, not WITHIN")
c = opened()
spend(c, "60.00")
spend(c, "60.00")
c.receipts[2]["amount"] = "1.00"
state, detail = check_cap(c.receipts)
check(state == CANNOT_CHECK and "verify" in detail,
      "an overspend hidden by editing an amount does not read WITHIN (the chain breaks): %s" % state)
c = opened(period=3600)
spend(c, "5.00", at="not a time")
check(check_cap(c.receipts)[0] == CANNOT_CHECK, "a period policy with an unreadable time is CANNOT CHECK")
check(check_cap(["x", None, 3])[0] == CANNOT_CHECK, "junk input is an answer, not an exception")
c = opened()
spend(c, "60.00", outcome="PAID")
state, detail = check_cap(c.receipts)
check(state == CANNOT_CHECK and "PAID" in detail, "a spend relabelled to an outcome it cannot count is CANNOT CHECK, not skipped: %s" % detail)
c = opened()
spend(c, "60.00")
c.stamp(what="policy in force", amount="9999.00", payee="acme", currency="USD", instrument="policy",
        rule="cap=9999.00 USD; allow=[acme]", outcome="POLICY", at=T0)
spend(c, "500.00")
check(check_cap(c.receipts)[0] == CANNOT_CHECK, "a second policy declared halfway cannot raise the cap: CANNOT CHECK")

print("differential: the live Policy and check_cap agree on the same random attempts")
import random  # noqa: E402
import calendar  # noqa: E402
import time as _time  # noqa: E402
rng = random.Random(20261127)  # nosec B311 - fixed seed so a failure reproduces; not security
disagree = 0
runs = 300
for _ in range(runs):
    period = rng.choice([0, 600, 3600])
    expires = rng.choice(["", "2026-01-01T02:00:00Z"])
    p = Policy(cap="100.00", currency="USD", allow=["acme", "bob"], period_seconds=period, expires_at=expires)
    c = opened(allow=("acme", "bob"), period=period, expires=expires)
    p._window_start = float(calendar.timegm(_time.strptime(T0, "%Y-%m-%dT%H:%M:%SZ")))
    t = p._window_start
    for _ in range(rng.randint(1, 12)):
        t += rng.choice([0, 1, 59, 600, 1800, 3599, 3600, 4000])
        amount = rng.choice(["1.00", "30.00", "55.50", "99.99", "100.00", "0.00", "-3.00"])
        payee = rng.choice(["acme", "bob", "mallory"])
        allowed, rule = p.check(amount, payee, now=t)
        if allowed:
            p.commit(amount)
        spend(c, amount, payee=payee, outcome="ACCEPTED" if allowed else "REFUSED",
              at=_time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime(t)))
    if check_cap(c.receipts)[0] != WITHIN_CAP:
        disagree += 1
check(disagree == 0, "%d random chains built by the live Policy, %d read as anything but WITHIN THE CAP" % (runs, disagree))
rng = random.Random(7)  # nosec B311 - fixed seed so a failure reproduces; not security
caught = 0
total = 0
for _ in range(200):
    p = Policy(cap="100.00", currency="USD", allow=["acme"])
    c = opened()
    spent_all = 0
    for _ in range(rng.randint(2, 6)):
        a = rng.choice([30, 40, 55])
        spent_all += a
        spend(c, "%d.00" % a)
    if spent_all > 100:
        total += 1
        caught += check_cap(c.receipts)[0] == VIOLATION
check(total > 0 and caught == total, "%d of %d chains that really went over (all ACCEPTED, no policy to refuse) are flagged" % (caught, total))

print()
if FAILS:
    print("FAILED: %d" % len(FAILS))
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("ALL GREEN")
