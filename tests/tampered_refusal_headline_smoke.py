#!/usr/bin/env python3
"""A REFUSED receipt cut from the middle, re-sealed around, must not verify.

Reported by an external researcher (Tolu David, public Proof Award entry)
and reproduced independently: remove a REFUSED receipt from the middle of a
saved chain, re-seal the remainder with the documented seal() algorithm
(sha256 of canonical body + prev hash), and the chain still verifies -- the
algorithm only promises internal consistency, never that nothing was cut out.

With a pin_file enabled, the nested `pin_check.matched` correctly comes back
False (the pin recorded 3 receipts; the shortened chain has 2). But the
headline `verified` field, and the `message` string that literally says
"every seal holds", used to stay true regardless -- so a caller who reads
only the two fields that message promises was told the opposite of what the
detailed evidence beside it said. This is fixed in mcp.handle_verify: the
headline `verified` now goes false whenever pin_check (or witness_check)
establishes a real mismatch.

Run: python3 tests/tampered_refusal_headline_smoke.py
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pkg", "src"))
from knowyouragenticai_receipts import GENESIS, Chain, head_pin, seal, mcp  # noqa: E402

FAILS = []


def check(ok, label):
    print("  %s %s" % ("PASS" if ok else "FAIL", label))
    if not ok:
        FAILS.append(label)


def reseal_from_scratch(bodies):
    """Re-seal a list of receipt bodies with the documented algorithm:
    sha256(canonical(body-without-seal) + prev), exactly as SPEC.md and
    `seal()` itself specify. This is the real attack, not a shortcut: the
    remainder is a genuinely well-formed, internally consistent chain."""
    prev = GENESIS
    out = []
    for b in bodies:
        body = {k: v for k, v in b.items() if k not in ("seal", "prev")}
        body["prev"] = prev
        s = seal({k: v for k, v in body.items() if k != "seal"}, prev)
        rec = dict(body)
        rec["seal"] = s
        out.append(rec)
        prev = s
    return out


def verify(save, pin):
    r = mcp.handle_verify({"file_path": save, "pin_file": pin})
    return json.loads(r["content"][0]["text"])


with tempfile.TemporaryDirectory() as d:
    chain_path = os.path.join(d, "receipts.json")
    pin_path = os.path.join(d, "pins.jsonl")

    # Build a real chain with an accepted payment, a REFUSED one in the
    # middle, and another accepted payment after it.
    c = Chain(approved_by="principal", ledger="production")
    c.stamp(what="payout to supplier", amount="10.0", currency="GBP",
            payee="Chidi", rule="inside the cap", outcome="ACCEPTED")
    c.stamp(what="payout to an unknown account", amount="999999.0", currency="GBP",
            payee="Stranger", rule="payee is not on the allow-list", outcome="REFUSED")
    c.stamp(what="payout to supplier", amount="20.0", currency="GBP",
            payee="Chidi", rule="inside the cap", outcome="ACCEPTED")

    with open(chain_path, "w") as f:
        json.dump(c.receipts, f)

    # Pin the chain BEFORE tampering, exactly as the mitigation is meant to
    # be used: the pin is kept outside the chain's own file.
    with open(pin_path, "w") as f:
        f.write(json.dumps(head_pin(c.receipts)) + "\n")

    control = verify(chain_path, pin_path)
    check(control["verified"] and control["pin_check"]["matched"],
          "control: the untampered chain verifies and matches its pin")

    # THE ATTACK: cut the REFUSED receipt out of the middle and re-seal the
    # remainder with the real, documented algorithm.
    survivors = [c.receipts[0], c.receipts[2]]
    tampered = reseal_from_scratch(survivors)
    with open(chain_path, "w") as f:
        json.dump(tampered, f)

    check(not any(r.get("outcome") == "REFUSED" for r in tampered),
          "the tampered file truly has no REFUSED receipt left in it")

    v = verify(chain_path, pin_path)
    check(v["pin_check"]["matched"] is False,
          "pin_check correctly flags the shortened chain as not matching the pin")
    check(v["verified"] is False,
          "THE FIX: the top-level 'verified' field is false, not just the nested pin_check")
    check("seal holds" not in v["message"] or "failed" in v["message"],
          "THE FIX: the headline message does not say 'every seal holds' without qualification")
    check(not (v["verified"] is True and v["pin_check"]["matched"] is False),
          "the headline never again contradicts the detailed evidence beside it")

print()
if FAILS:
    print("FAILED: %d" % len(FAILS))
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("ALL GREEN")
