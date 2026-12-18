#!/usr/bin/env python3
"""A KYA-OS delegation pointer rides in agent_ref, and claims nothing.

SPEC.md section 6e. The pointer is a name, not evidence: carrying it must not change what a
verifier reports, and a malformed one must be refused before it is sealed forever.

Run: python3 tests/delegation_ref_smoke.py
"""
import hashlib
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pkg", "src"))
from knowyouragenticai_receipts import (  # noqa: E402
    Chain, assurance, delegation_ref, is_delegation_ref, verify)

FAILS = []
HEX = hashlib.sha256(b"a credential the caller already holds").hexdigest()


def check(ok, label):
    print("  %s %s" % ("PASS" if ok else "FAIL", label))
    if not ok:
        FAILS.append(label)


def refused(value):
    try:
        delegation_ref(value)
        return False
    except ValueError:
        return True


print("the pointer has one shape")
ref = delegation_ref(HEX)
check(ref == "kya-os-delegation:sha256:" + HEX, "built from 64 hex digits")
check(delegation_ref("sha256:" + HEX) == ref, "built from the sha256: form KYA-OS names delegationRef")
check(len(ref) == 89, "89 characters, counted not estimated; got %d" % len(ref))
check(is_delegation_ref(ref) and not is_delegation_ref(HEX) and not is_delegation_ref(None), "is_delegation_ref knows the shape")
check(not is_delegation_ref(ref + "x") and not is_delegation_ref(ref + "\n") and not is_delegation_ref("x" + ref),
      "is_delegation_ref rejects a pointer with anything before or after it")
for label, bad in (("upper case", HEX.upper()), ("63 digits", HEX[:-1]), ("65 digits", HEX + "0"),
                   ("not hex", "g" * 64), ("a different scheme", "sha512:" + HEX), ("empty", ""),
                   ("a trailing newline", HEX + "\n"), ("a space", " " + HEX), ("a number", 5),
                   ("none", None)):
    check(refused(bad), "refused, not repaired: %s" % label)

print("it rides in a receipt and claims nothing")
c = Chain()
c.stamp(what="pay", amount="5.00", currency="USD", payee="acme", rule="r", outcome="ACCEPTED",
        agent_ref=ref)
check(c.receipts[0]["agent_ref"] == ref, "sealed into the receipt as agent_ref")
check(verify(c.receipts) == (True, 0), "the chain verifies")
plain = Chain()
plain.stamp(what="pay", amount="5.00", currency="USD", payee="acme", rule="r", outcome="ACCEPTED")
check(assurance(c.receipts) == assurance(plain.receipts),
      "carrying a pointer does not change the assurance level: %s" % (assurance(c.receipts),))
check(len(ref) <= 256, "it fits agent_ref's 256-character limit")
tampered = [dict(c.receipts[0], agent_ref=delegation_ref("0" * 64))]
check(verify(tampered)[0] is False, "swapping the pointer afterwards breaks the seal")

print()
if FAILS:
    print("FAILED: %d" % len(FAILS))
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("ALL GREEN")
