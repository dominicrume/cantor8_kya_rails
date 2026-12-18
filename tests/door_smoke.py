#!/usr/bin/env python3
"""A two-way door is reversible, so it seals with nothing extra: a mistake is
caught on review. A one-way door is not (closing an alert, moving money,
disabling an account), and `stamp()` refuses to seal one without a valid
approval already sealed into the same chain (SPEC 6h).

Built failure first (a one-way action with no approval goes through), then
each shape `stamp()` is supposed to accept or refuse.

Run: python3 tests/door_smoke.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pkg", "src"))
from knowyouragenticai_receipts import ApprovalRequired, Chain  # noqa: E402

FAILS = []


def check(ok, label):
    print("  %s %s" % ("PASS" if ok else "FAIL", label))
    if not ok:
        FAILS.append(label)


def base(**kw):
    args = dict(what="pay", amount="1.00", currency="USD", payee="acme", rule="cap", outcome="ACCEPTED")
    args.update(kw)
    return args


def raises(exc_type, fn):
    try:
        fn()
        return False
    except exc_type:
        return True


def main():
    print("Unclassified and two-way doors seal exactly as before")
    c = Chain()
    r = c.stamp(**base())
    check("door_type" not in r, "unclassified stamp carries no door_type key")
    c2 = Chain()
    r2 = c2.stamp(**base(door_type="two_way"))
    check(c2.verify() == (True, 0), "two-way door with no approval fields seals")
    check(r2["door_type"] == "two_way", "two-way door's own key reads back correctly")

    print("\nA one-way action is refused the FAILURE case first")
    c3 = Chain()
    check(raises(ApprovalRequired, lambda: c3.stamp(**base(door_type="one_way"))),
          "one-way stamp with neither approval_status nor approval_ref is refused")
    check(len(c3.receipts) == 0, "the refused stamp left nothing sealed")

    print("\nThe approval receipt itself")
    c4 = Chain()
    approval = c4.stamp(**base(what="approve payment", outcome="DECISION", approved_by="Rume",
                                door_type="one_way", approval_status="approved"))
    check(approval["approval_status"] == "approved", "approval receipt carries approval_status")
    check("approval_ref" not in approval, "an approval receipt carries no approval_ref of its own")

    print("\nThe gated action, pointing at that approval")
    action = c4.stamp(**base(door_type="one_way", approval_ref=approval["n"]))
    check(c4.verify() == (True, 0), "action referencing a real approval seals and the chain verifies")
    check(action["approval_ref"] == approval["n"], "action's approval_ref matches the approval's n")

    print("\nA rejected decision does not gate an action")
    c5 = Chain()
    rejection = c5.stamp(**base(what="approve payment", outcome="DECISION", approved_by="Rume",
                                 door_type="one_way", approval_status="rejected"))
    check(raises(ApprovalRequired, lambda: c5.stamp(**base(door_type="one_way", approval_ref=rejection["n"]))),
          "approval_ref pointing at a REJECTED decision is refused, not auto-approved")

    print("\nA pending decision does not gate an action either")
    c6 = Chain()
    pending = c6.stamp(**base(what="approve payment", outcome="DECISION", approved_by="Rume",
                               door_type="one_way", approval_status="pending"))
    check(raises(ApprovalRequired, lambda: c6.stamp(**base(door_type="one_way", approval_ref=pending["n"]))),
          "approval_ref pointing at a PENDING decision is refused")

    print("\nA bogus approval_ref (nothing there, or pointing at the wrong kind of receipt)")
    c7 = Chain()
    c7.stamp(**base())  # an ordinary two_way-shaped receipt at n=1, no door_type at all
    check(raises(ApprovalRequired, lambda: c7.stamp(**base(door_type="one_way", approval_ref=1))),
          "approval_ref pointing at an unclassified receipt is refused")
    check(raises(ApprovalRequired, lambda: c7.stamp(**base(door_type="one_way", approval_ref=99))),
          "approval_ref pointing at nothing is refused")

    print("\nThere is no auto_approved, anywhere")
    c8 = Chain()
    check(raises(ApprovalRequired, lambda: c8.stamp(**base(approval_status="auto_approved"))),
          "approval_status=\"auto_approved\" is rejected outright, not just for one-way")

    print("\nA decision and an action cannot be the same receipt")
    c9 = Chain()
    check(raises(ApprovalRequired, lambda: c9.stamp(**base(door_type="one_way",
                                                            approval_status="approved", approval_ref=1))),
          "approval_status and approval_ref together on one stamp is refused")

    print("\nApproval fields on a non-one-way stamp are refused, not silently ignored")
    c10 = Chain()
    check(raises(ApprovalRequired, lambda: c10.stamp(**base(approval_status="approved"))),
          "approval_status with no door_type is refused")
    check(raises(ApprovalRequired, lambda: c10.stamp(**base(door_type="two_way", approval_status="approved"))),
          "approval_status on a two_way stamp is refused")

    print()
    if FAILS:
        print("%d FAILED:" % len(FAILS))
        for f in FAILS:
            print("  -", f)
        sys.exit(1)
    print("All door_type/approval checks passed.")


if __name__ == "__main__":
    main()
