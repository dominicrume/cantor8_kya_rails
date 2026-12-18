#!/usr/bin/env python3
"""Does the auditor receive the preimage of a commitment the ledger checks?

    python3 tools/who_sees_the_preimage.py

THE QUESTION. step-0-refusal/daml/Preimage.daml moves the commitment check
onto the ledger: a PrivateAction holds the salt, action and detail in
plaintext with the auditor outside it, `Execute` recomputes the hash and
compares it with the Commitment, and `Settle` consumes the Commitment and the
ExecutionResult together. The design is from forum.canton.network topic 9505:
pmjpawelec (23 November 2026) and michaelwhite (24 November 2026).

Daml Script cannot say whether it works, because Daml Script cannot read the
update stream. Every test in PreimageTest.daml can pass while the auditor is
sent the plaintext, which is exactly how the first version of Attempt.daml was
wrong on 14 November 2026. So this starts a real Canton sandbox and reads what
the auditor's party is actually sent.

WHAT IT DOES, in the order it runs.

  CONTROL 1  the OLD path. `RefuseAttempt` is documented to disclose its salt,
             action and detail to the auditor. It is run with marker strings
             and the auditor MUST receive all three. If the tool cannot see a
             leak that is meant to happen it cannot see one that is not, and it
             refuses to report.
  CONTROL 2  the owner submitted everything, so it MUST see its own markers.
  CHECK      the NEW path (Commitment, PrivateAction, Execute, Settle) is run
             with different markers. The auditor's stream is searched for the
             salt, the action and the detail and none may appear. It must
             contain the hash, the ExecutionResult and the Settlement, which
             shows the tool is reading a stream that has the auditor's own
             events in it. It must contain no PrivateAction event and no
             `Execute` exercise.
  PLANT      the leak is then PUT IN: the new path's own markers are sent down
             the old, leaky path. The same search over the same stream MUST
             now flag them. A check that cannot go red proves nothing, so this
             is what shows the CHECK above was able to.

WHAT IT CANNOT SHOW, said before the result so it is not oversold.
  * One participant hosts every party, so this is what the ledger delivers to
    each PARTY through the Ledger API, not a statement about what a separate
    participant is sent or stores. tools/does_the_auditors_copy_survive.py
    starts two participants; this tool does not.
  * The owner, the actor and the guardian are signatories of PrivateAction and
    see the plaintext. That is reported, not hidden.
  * The auditor still learns that an execution happened, its hash and when.
  * It measures the API as it is TODAY. A new free-text argument on any choice
    would have to be added to the markers to be measured.

Stdlib only, per THE-RULES.md.
"""
import json
import sys

from canton_sandbox import (REFUSAL_CHAIN, Sandbox, build_chain, have_daml,
                            when_packages_ready)
import can_the_auditor_tell as T
import who_sees_the_attempt_arguments as W

SECRET = {"salt": "PRE-SALT-0123456789-ABCDEFGHIJKLMNOPQRSTU",
          "action": "PRE-ACTION-pay-1000-to-mallory",
          "detail": "PRE-DETAIL-xyz"}
CONTROL = {"salt": "CTL-SALT-0123456789-ABCDEFGHIJKLMNOPQRSTU",
           "action": "CTL-ACTION-pay-5-to-eve",
           "detail": "CTL-DETAIL-abc"}


def tid(template):
    return T.tid("Preimage", template)


def create(actors, template, args):
    tx = T.submit(actors, [{"CreateCommand": {
        "templateId": tid(template), "createArguments": args}}])
    return T.created(tx, "Preimage", template)


def exercise(actors, template, cid, choice, args):
    return T.submit(actors, [{"ExerciseCommand": {
        "templateId": tid(template), "contractId": cid,
        "choice": choice, "choiceArgument": args}}])


def kinds(text_json):
    """Every ledger event in a stream, as (kind, template, choice)."""
    out = []

    def walk(node):
        if isinstance(node, dict):
            for kind in ("CreatedEvent", "ExercisedEvent", "ArchivedEvent"):
                ev = node.get(kind)
                if isinstance(ev, dict):
                    name = ev.get("templateId", "").split(":")[-1]
                    out.append((kind, name, ev.get("choice", "")))
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(json.loads(text_json))
    return out


def new_path(p, needles):
    """Commitment, PrivateAction, Execute, Settle. Returns the commitment."""
    who = [p["owner"], p["actor"]]
    everyone = who + [p["guardian"]]
    digest = W.commitment(**needles)
    base = {"owner": p["owner"], "actor": p["actor"],
            "guardian": p["guardian"], "auditor": p["auditor"]}
    cid = create(everyone, "Commitment", dict(
        base, commitment=digest, committedAt="2026-11-24T00:00:00Z"))
    pa = create(everyone, "PrivateAction", dict(
        base, commitmentId=cid, **needles))
    tx = exercise(who, "PrivateAction", pa, "Execute", {})
    result = T.created(tx, "Preimage", "ExecutionResult")
    exercise(who, "Commitment", cid, "Settle", {"result": result})
    return digest


def old_path(p, needles, journal):
    """Open, then RefuseAttempt with the plaintext, which discloses it."""
    who = [p["owner"], p["actor"]]
    tx = W.exercise(who, journal, "Open",
                    {"commitment": W.commitment(**needles)})
    attempt = T.created(tx, "Attempt", "Attempt")
    W.on_attempt(who, attempt, "RefuseAttempt", dict(needles, rule="control"))
    return T.created(tx, "Journal", "AttemptJournal")


def seen(p, party, needles):
    return W.found(W.stream(p[party]), needles)


def controls(p):
    """Run the old, leaky path and require the auditor and owner to see it.
    Returns the journal to reuse, or None when the tool cannot see a leak."""
    journal = when_packages_ready(
        lambda: T.build(p["owner"], p["actor"], p["guardian"], p["auditor"]))
    T.say("CONTROLS (the old path, which is documented to disclose)")
    journal = old_path(p, CONTROL, journal)
    ctl = {n: len(seen(p, n, CONTROL)) for n in ("auditor", "owner")}
    for name, n in ctl.items():
        T.say("  %-9s received %d of 3 control markers" % (name, n))
    if ctl["auditor"] != 3 or ctl["owner"] != 3:
        T.say("CONTROL FAILED: a leak that is meant to happen was not seen.")
        T.say("The tool cannot see leaks. Refusing to report.")
        return None
    T.say("  controls pass: this tool can see what the auditor is sent.")
    return journal


def check_new_path(p):
    """Run the new path and report. Returns (leaked, shape_ok)."""
    T.say("\nTHE NEW PATH (Commitment, PrivateAction, Execute, Settle)")
    digest = new_path(p, SECRET)
    stream_text = W.stream(p["auditor"])
    leaked = W.found(stream_text, SECRET)
    events = kinds(stream_text)
    names = sorted({n for _, n, _ in events})
    T.say("  auditor received events for: %s" % ", ".join(names))
    T.say("  auditor received the hash: %s" % (digest in stream_text))
    T.say("  auditor received salt, action or detail: %s"
          % (", ".join(leaked) if leaked else "none of the three"))
    for who in ("owner", "guardian"):
        T.say("  %-9s received %d of 3 markers (a signatory, by design)"
              % (who, len(seen(p, who, SECRET))))
    shape_ok = (digest in stream_text
                and {"Commitment", "ExecutionResult", "Settlement"} <= set(names)
                and "PrivateAction" not in names
                and not any(c == "Execute" for _, _, c in events))
    T.say("  auditor stream has its own events and none of PrivateAction: %s"
          % shape_ok)
    return leaked, shape_ok


def plant(p, journal):
    """Send the same markers down the leaky path; the search must flag them."""
    T.say("\nPLANT (send the same markers down the leaky path)")
    old_path(p, SECRET, journal)
    planted = W.found(W.stream(p["auditor"]), SECRET)
    T.say("  the same search now finds %d of 3 markers" % len(planted))
    caught = len(planted) == 3
    T.say("  the tool %s a planted leak" % ("FLAGS" if caught else "MISSED"))
    return caught


def run(p):
    journal = controls(p)
    if journal is None:
        return 1
    leaked, shape_ok = check_new_path(p)
    caught = plant(p, journal)
    ok = (not leaked) and shape_ok and caught
    T.say("\nRESULT: " + (
        "the preimage did not reach the auditor, and the tool can tell." if ok
        else "FAILED: see the lines above."))
    return 0 if ok else 1


def play():
    p = {n: T.party(n) for n in ("owner", "actor", "guardian", "auditor")}
    return run(p)


def main():
    if T.ledger_running():
        return play()
    if not have_daml() or not build_chain(REFUSAL_CHAIN):
        return 1
    box = Sandbox(T.DAR, extra=["--json-api-port", T.BASE.rsplit(":", 1)[1]])
    try:
        return play() if box.start() else 1
    finally:
        box.stop()


if __name__ == "__main__":
    sys.exit(main())
