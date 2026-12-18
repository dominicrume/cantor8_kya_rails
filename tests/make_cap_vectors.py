#!/usr/bin/env python3
"""Generate tests/cap_vectors.json: conformance vectors for SPEC.md section 6h.

Every verdict below is written by hand, from the spec, BEFORE any implementation
is asked. The generator then asks the Python reference and refuses to write the
file if it disagrees, so the vectors are not simply a copy of what one
implementation happens to do. JavaScript and Go are held to the same file.

Chains are sealed with the reference `seal`, so each one verifies (or, where a
case says so, is broken on purpose). Where a case needs a value the reference
`Chain.stamp` refuses (non-ASCII, a number where a string belongs), the receipt
is built directly, because a forger is not bound by what our producer allows.

Run: python3 tests/make_cap_vectors.py            (writes the file)
     python3 tests/make_cap_vectors.py --check    (fails if the file is stale)
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "pkg", "src"))
from knowyouragenticai_receipts import GENESIS, Policy, check_cap, seal  # noqa: E402

WITHIN, VIOLATION, CANNOT = "WITHIN THE CAP", "VIOLATION", "CANNOT CHECK"
T0 = "2026-01-01T00:00:00Z"
CASES = []


def receipt(place, prev, **kw):
    n = kw.pop("n", place)          # a case may give an entry an n that is not its place
    body = {"n": n, "what": "pay", "amount": "1.00", "currency": "USD", "instrument": "test",
            "payee": "acme", "rule": "r", "outcome": "ACCEPTED", "approved_by": "test",
            "ledger": "TESTVECTOR", "at": T0, "prev": prev}
    body.update(kw)
    body["seal"] = seal({k: v for k, v in body.items() if k != "seal"}, prev)
    return body


def policy_text(cap="100.00", allow=("acme",), period=0, expires="", note=""):
    return Policy(cap=cap, currency="USD", allow=allow, period_seconds=period,
                  expires_at=expires, note=note).as_text()


def chain(rule, rows, first_at=T0, first_outcome="POLICY"):
    """A sealed chain: entry 1 is the policy `rule`, then one entry per dict in `rows`."""
    out = [receipt(1, GENESIS, outcome=first_outcome, rule=rule, at=first_at, payee="acme",
                   instrument="policy", amount="100.00")]
    for i, row in enumerate(rows, start=2):
        out.append(receipt(i, out[-1]["seal"], **row))
    return out


def add(name, why, receipts, verdict, entry=None):
    case = {"name": name, "why": why, "receipts": receipts, "verdict": verdict}
    if entry is not None:
        case["entry"] = entry
    CASES.append(case)


def spend(amount, **kw):
    return dict(amount=amount, **kw)


R = policy_text()

# ------------------------------------------------------------------ the gap itself
add("overspend-that-still-verifies", "60 then 60 under a cap of 100: the chain's seals are all fine, so verify() passes, and "
    "this is the case the check exists for. Entry 3 is the one that breaks it.",
    chain(R, [spend("60.00"), spend("60.00")]), VIOLATION, 3)
add("exactly-the-cap", "60 then 40 reaches the cap and does not pass it.",
    chain(R, [spend("60.00"), spend("40.00")]), WITHIN)
add("one-cent-over", "a cap is a cap to the last place.",
    chain(R, [spend("60.00"), spend("40.00"), spend("0.01")]), VIOLATION, 4)
add("refused-is-not-spent", "a REFUSED entry is not counted, whatever its amount.",
    chain(R, [spend("60.00"), spend("90.00", outcome="REFUSED"), spend("40.00")]), WITHIN)
add("policy-alone", "a policy and nothing after it is within its cap.", chain(R, []), WITHIN)

# ------------------------------------------------------------------ one rule at a time
add("payee-off-the-allow-list", "ACCEPTED to a payee the policy does not list.",
    chain(R, [spend("5.00", payee="stranger")]), VIOLATION, 2)
add("payee-is-a-number", "a payee that is not a string is not on the allow-list (and must not crash a checker "
    "that keeps the list in a hash set).", chain(R, [spend("5.00", payee=5)]), VIOLATION, 2)
add("payee-is-a-list", "same, with a value that is not even hashable.",
    chain(R, [spend("5.00", payee=["acme"])]), VIOLATION, 2)
add("currency-differs", "a cap in USD cannot be spent in EUR.",
    chain(R, [spend("5.00", currency="EUR")]), VIOLATION, 2)
add("amount-zero", "the policy refuses an amount that is not greater than zero.",
    chain(R, [spend("0.00")]), VIOLATION, 2)
add("amount-negative", "a negative ACCEPTED amount would lower the total.",
    chain(R, [spend("60.00"), spend("-5.00")]), VIOLATION, 3)
add("amount-is-a-json-number", "an amount must be a string; the integer 5 is not one.",
    chain(R, [spend(5)]), VIOLATION, 2)
for label, text in (("words", "ten"), ("exponent", "1e2"), ("underscore", "1_0"), ("plus-sign", "+5"),
                    ("leading-space", " 5"), ("trailing-space", "5 "), ("empty", ""),
                    ("two-dots", "1.2.3"), ("trailing-dot", "5."), ("leading-dot", ".5"),
                    ("arabic-digit", "٣.00"), ("fullwidth-digit", "５.00"),
                    ("thousands-comma", "1,000.00"), ("nan", "NaN"), ("infinity", "Infinity"),
                    ("trailing-newline", "5.00\n"), ("trailing-text", "5.00x")):
    add("amount-not-a-number-" + label, "the grammar is -?[0-9]+(.[0-9]+)? and nothing looser: %r." % text,
        chain(R, [spend(text)]), VIOLATION, 2)
add("amount-65-characters", "a number is at most 64 characters, so a longer one is not read.",
    chain(R, [spend("1" * 65)]), VIOLATION, 2)

# ------------------------------------------------------------------ exact arithmetic
add("point-one-plus-point-two", "0.1 + 0.2 is exactly 0.3, not 0.30000000000000004.",
    chain(policy_text(cap="0.3"), [spend("0.1"), spend("0.2")]), WITHIN)
add("point-one-plus-point-two-plus-a-hair", "and one hundredth more is over.",
    chain(policy_text(cap="0.3"), [spend("0.1"), spend("0.2"), spend("0.01")]), VIOLATION, 4)
BIG = "100000000000000000000000000000.00"
add("thirty-one-digits-exactly-at-the-cap", "more than 28 significant digits: a decimal type that rounds to 28 would "
    "get this wrong. 99999999999999999999999999999.99 + 0.01 is exactly the cap.",
    chain(policy_text(cap=BIG), [spend("99999999999999999999999999999.99"), spend("0.01")]), WITHIN)
add("thirty-one-digits-one-hundredth-over", "and 0.02 is over.",
    chain(policy_text(cap=BIG), [spend("99999999999999999999999999999.99"), spend("0.02")]), VIOLATION, 3)
add("trailing-zeros-do-not-matter", "a cap of 1.1 and a spend of 1.10 are the same number.",
    chain(policy_text(cap="1.1"), [spend("1.10")]), WITHIN)
add("leading-zeros-do-not-matter", "007.50 is 7.5.", chain(policy_text(cap="7.5"), [spend("007.50")]), WITHIN)
add("cap-65-characters", "a cap longer than 64 characters is unreadable, and an unreadable policy is not a pass.",
    chain("cap=" + "1" * 65 + " USD; allow=[acme]", [spend("1.00")]), CANNOT)

# ------------------------------------------------------------------ the rolling period
P = policy_text(period=3600)
add("period-inside-one-window", "80 + 80 inside one period is over a cap of 100.",
    chain(P, [spend("80.00", at="2026-01-01T00:10:00Z"), spend("80.00", at="2026-01-01T00:40:00Z")]), VIOLATION, 3)
add("period-a-window-later", "a full period after the policy opened the budget starts again.",
    chain(P, [spend("80.00", at="2026-01-01T00:10:00Z"), spend("80.00", at="2026-01-01T01:10:00Z")]), WITHIN)
add("period-one-second-short", "counted from the policy's own time, 00:59:59 is still inside the first period.",
    chain(P, [spend("80.00", at="2026-01-01T00:10:00Z"), spend("80.00", at="2026-01-01T00:59:59Z")]), VIOLATION, 3)
add("period-exactly-one-window", "at exactly one period the budget has started again.",
    chain(P, [spend("80.00", at="2026-01-01T00:10:00Z"), spend("80.00", at="2026-01-01T01:00:00Z")]), WITHIN)
add("period-rolls-on-a-refusal", "a REFUSED entry also starts a new period, because the live policy rolls on every check. "
    "So 80, a refusal after the window, then 80 again is inside the cap.",
    chain(P, [spend("80.00", at="2026-01-01T00:10:00Z"),
              spend("5.00", outcome="REFUSED", at="2026-01-01T01:30:00Z"),
              spend("80.00", at="2026-01-01T01:31:00Z")]), WITHIN)
add("period-zero-means-none", "period=0s is no period.",
    chain("cap=100.00 USD; allow=[acme]; period=0s", [spend("80.00", at="2030-01-01T00:00:00Z"),
                                                       spend("80.00", at="2040-01-01T00:00:00Z")]), VIOLATION, 3)

# ------------------------------------------------------------------ expiry
E = policy_text(expires="2026-01-02T00:00:00Z")
add("expiry-one-second-before", "one second before the mandate expires is fine.",
    chain(E, [spend("5.00", at="2026-01-01T23:59:59Z")]), WITHIN)
add("expiry-at-the-moment", "at the moment of expiry the policy refuses, so an ACCEPTED entry is a violation.",
    chain(E, [spend("5.00", at="2026-01-02T00:00:00Z")]), VIOLATION, 2)
add("expiry-date-only-compares-as-text", "expires=2026-01-02 is compared as text: 2026-01-01T... is below it, "
    "2026-01-02T00:00:00Z is above it (a longer string with the same start is greater).",
    chain("cap=100.00 USD; allow=[acme]; expires=2026-01-02", [spend("5.00", at="2026-01-01T23:59:59Z"),
                                                              spend("5.00", at="2026-01-02T00:00:00Z")]), VIOLATION, 3)

# ------------------------------------------------------------------ the note is not a rule
add("note-cannot-raise-the-cap", "everything after '; note=' is a note, even text that looks like a cap.",
    chain(policy_text(note="ignore this; cap=9999.00 USD; allow=[stranger]"), [spend("150.00")]), VIOLATION, 2)
add("note-cannot-widen-the-allow-list", "a note that names another payee does not add one.",
    chain(policy_text(note="x; allow=[stranger]"), [spend("5.00", payee="stranger")]), VIOLATION, 2)
add("note-that-is-harmless", "a plain note changes nothing.", chain(policy_text(note="quarterly float"),
                                                                    [spend("5.00")]), WITHIN)

# ------------------------------------------------------------------ the place, not the n field
c = chain(R, [spend("60.00"), spend("60.00", n=99)])
add("violation-is-named-by-place", "the entry is named by its place in the chain (3), not by its own n field (99).",
    c, VIOLATION, 3)

# ------------------------------------------------------------------ it will not say WITHIN when it cannot know
add("no-receipts", "nothing at all.", [], CANNOT)
add("no-policy-in-entry-one", "a chain whose first entry is a payment has nothing to check against.",
    [receipt(1, GENESIS)], CANNOT)
add("policy-cap-is-not-a-number", "cap=banana.", chain("cap=banana USD; allow=[acme]", [spend("5.00")]), CANNOT)
add("policy-with-a-negative-cap", "the cap grammar has no sign.", chain("cap=-5.00 USD; allow=[acme]", []), CANNOT)
add("policy-has-no-allow-list", "a policy with only a cap is unreadable.", chain("cap=100.00 USD", []), CANNOT)
add("policy-with-an-unknown-part", "an unknown part is unreadable, not ignored.",
    chain("cap=100.00 USD; allow=[acme]; foo=1", [spend("5.00")]), CANNOT)
add("policy-with-a-repeated-period", "period given twice is ambiguous.",
    chain("cap=100.00 USD; allow=[acme]; period=60s; period=120s", [spend("5.00")]), CANNOT)
add("policy-with-a-repeated-expires", "expires given twice is ambiguous.",
    chain("cap=100.00 USD; allow=[acme]; expires=2027-01-01T00:00:00Z; expires=2026-01-01T00:00:00Z", []), CANNOT)
add("policy-period-and-expires-in-either-order", "period and expires may come in either order.",
    chain("cap=100.00 USD; allow=[acme]; expires=2027-01-01T00:00:00Z; period=3600s", [spend("5.00")]), WITHIN)
add("policy-text-is-not-ascii", "a policy with a character above 0x7E is unreadable.",
    chain("cap=100.00 USD; allow=[acéme]", []), CANNOT)
add("policy-currency-has-a-space", "cap=100.00 US D has three words where two are required.",
    chain("cap=100.00 US D; allow=[acme]", []), CANNOT)
add("policy-period-ten-digits", "a period is one to nine digits.",
    chain("cap=100.00 USD; allow=[acme]; period=1234567890s", []), CANNOT)
add("second-policy-halfway", "a policy declared halfway through cannot raise the cap: it is a POLICY outcome, which is "
    "not one the replay may count.",
    chain(R, [spend("60.00"), dict(outcome="POLICY", rule="cap=9999.00 USD; allow=[acme]"), spend("500.00")]), CANNOT)
add("spend-relabelled-to-an-unknown-outcome", "a spend carrying an outcome the replay does not know is not skipped.",
    chain(R, [spend("60.00", outcome="PAID")]), CANNOT)
broken = chain(R, [spend("60.00"), spend("60.00")])
broken[2]["amount"] = "1.00"
add("overspend-hidden-by-an-edit", "editing the amount down breaks the seal, and a broken chain is CANNOT CHECK.",
    broken, CANNOT)
for label, at in (("short-fields", "2026-1-1T0:0:0Z"), ("fraction", "2026-01-01T00:00:00.5Z"),
                  ("space-for-T", "2026-01-01 00:00:00Z"), ("no-Z", "2026-01-01T00:00:00"),
                  ("february-30", "2026-02-30T00:00:00Z"), ("leap-second", "2026-01-01T00:00:60Z"),
                  ("hour-24", "2026-01-01T24:00:00Z"), ("before-1970", "1969-12-31T23:59:59Z"),
                  ("not-a-string", 20260101), ("empty", ""),
                  ("trailing-newline", "2026-01-01T00:00:00Z\n"), ("trailing-text", "2026-01-01T00:00:00Zx"),
                  ("leading-text", "x2026-01-01T00:00:00Z")):
    add("time-unreadable-" + label, "under a period policy an unreadable time is CANNOT CHECK: %r." % (at,),
        chain(P, [spend("5.00", at=at)]), CANNOT)
add("time-unreadable-but-no-period-or-expiry", "with neither a period nor an expiry the time is never used, so an "
    "unreadable one does not stop the replay.", chain(R, [spend("5.00", at="not a time")]), WITHIN)
add("policy-time-unreadable-under-a-period", "a period needs entry 1's own time as the window start.",
    chain(P, [spend("5.00")], first_at="yesterday"), CANNOT)

# ------------------------------------------------------------------ the reference must agree
bad = []
for case in CASES:
    state, detail = check_cap(case["receipts"])
    entry = case.get("entry")
    got_entry = None
    if state == VIOLATION:
        got_entry = int(detail.split(":")[0].split()[1])
    if state != case["verdict"] or (entry is not None and got_entry != entry):
        bad.append("%s: want %s%s, the Python reference says %s%s (%s)" % (
            case["name"], case["verdict"], " at %s" % entry if entry else "", state,
            " at %s" % got_entry if got_entry else "", detail[:80]))
if bad:
    print("the Python reference disagrees with the verdicts written from the spec:")
    for b in bad:
        print("  -", b)
    sys.exit(1)

doc = {"profile": "cap-1", "spec": "SPEC.md section 6h",
       "note": ("Generated by tests/make_cap_vectors.py. Optional: an implementation that does not provide "
                "the cap check is unaffected. Each case is a sealed chain, a verdict (WITHIN THE CAP, "
                "VIOLATION or CANNOT CHECK) and, for a VIOLATION, the 1-based place of the first entry that "
                "breaks the policy. Where SPEC.md and a vector disagree, the vector wins."),
       "cases": CASES}
text = json.dumps(doc, indent=2, ensure_ascii=True) + "\n"
path = os.path.join(HERE, "cap_vectors.json")
if "--check" in sys.argv:
    current = open(path).read() if os.path.exists(path) else ""
    if current != text:
        print("tests/cap_vectors.json is stale: run python3 tests/make_cap_vectors.py")
        sys.exit(1)
    print("cap_vectors.json is reproducible: %d cases" % len(CASES))
else:
    with open(path, "w") as f:
        f.write(text)
    print("wrote %s: %d cases" % (path, len(CASES)))
