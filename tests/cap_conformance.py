#!/usr/bin/env python3
"""Prove the Python cap check conforms to SPEC.md section 6h.

Run: python3 tests/cap_conformance.py
Exit 0 when every verdict in tests/cap_vectors.json is reproduced, 1 otherwise.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "pkg", "src"))
from knowyouragenticai_receipts import VIOLATION, check_cap  # noqa: E402

V = json.load(open(os.path.join(HERE, "cap_vectors.json")))
fails = []

print("cap check %s - Python conformance" % V["profile"])
for c in V["cases"]:
    state, detail = check_cap(c["receipts"])
    entry = None
    if state == VIOLATION:
        found = re.match(r"entry (\d+):", detail)
        entry = int(found.group(1)) if found else None
    ok = state == c["verdict"] and (c.get("entry") is None or entry == c["entry"])
    if not ok:
        fails.append("%s: want %s%s, got %s%s" % (
            c["name"], c["verdict"], " at %s" % c["entry"] if c.get("entry") else "",
            state, " at %s" % entry if entry else ""))
    print("  %s %s" % ("PASS" if ok else "FAIL", c["name"]))

print()
if fails:
    print("NOT CONFORMANT - %d failure(s):" % len(fails))
    for f in fails:
        print("  -", f)
    sys.exit(1)
print("CONFORMANT: %d/%d cases" % (len(V["cases"]), len(V["cases"])))
