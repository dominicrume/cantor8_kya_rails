#!/usr/bin/env python3
"""Prune the audited party's node PAST the refusals. Does the auditor keep them?

    python3 tools/prune_past_the_refusals.py

This is the remaining step that tools/does_the_auditors_copy_survive.py named.
That tool showed pruning is per participant but could only prune at offset 1,
so the pruned range did not contain a refusal. This one prunes past them.

WHO ASKED, quoted. PREDGE, forum.canton.network topic 9114, 2026-11-17:

    "On LocalNet I'd host the auditor on its own participant (app-user vs.
    sv is enough), then: 20 refusals through the choice-observer path; prune
    the operator's participant past those offsets; read back from the
    auditor's participant. If the auditor is the choice observer, the count
    and positions should survive step 2 unchanged. The same run with the
    auditor as a plain contract observer should come back empty, which also
    gives the CIP a test for the informee rule."

THE ONE SETTING, found by changing one thing at a time (record in
docs/evidence/two-participant/prune-past-the-refusals.md):

  1. Default config: prune refused with
       UNSAFE_TO_PRUNE ... due to ACS background reconciliation
     The synchronizer's reconciliation interval (1m) had not produced a
     commitment. Setting it to 1s (a dynamic synchronizer parameter) moved the
     refusal on to the next one.
  2. Then: UNSAFE_TO_PRUNE ... due to max deduplication duration of 168h.
     Canton documents `ledger-api.max-deduplication-duration` as the window
     pruning must respect ("the minimal retention period for pruning is at
     least the configured maximum deduplication period",
     https://docs.canton.network/overview/reference/pruning). On a participant
     it is `init.ledger-api.max-deduplication-duration`. Set to 1s, prune
     reaches past recent events.

THAT SETTING IS TEST-ONLY. It lives in two-prunable.conf, an overlay for a
throwaway in-memory node. A node that holds real data must keep the default.

SCENARIOS, each with the same 20 refusals (a non-consuming Signal exercise):

  A. auditor is a CHOICE OBSERVER. Control first: the auditor's node must
     read all 20 before any pruning, or the run stops at NOT SETTLED. Then
     the OWNER's node is pruned past them, and both nodes are read again.
  B. auditor is only a PLAIN CONTRACT OBSERVER of the source contract.
  C. CONTROL BREAK: same as A, but the AUDITOR's node is pruned instead. The
     result must flip, or the harness proves nothing.
  D. CONTROL BREAK: auditor is no observer of anything. Must read 0.

Everything is read from each node's own Ledger API, and positions are the
refusal numbers carried in the exercise arguments, because offsets differ
between participants.

Stdlib only, per THE-RULES.md.
"""
import json
import os
import shutil
import signal
import socket
import subprocess  # nosec B404
import sys
import tempfile
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import does_the_auditors_copy_survive as base  # noqa: E402
from canton_sandbox import REFUSAL_CHAIN, build_chain, have_daml  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVIDENCE = os.path.join(ROOT, "docs", "evidence", "two-participant")
TEST_DAR = os.path.join(ROOT, "step-0-refusal", "test", ".daml", "dist",
                        "canton-refusal-record-test-1.0.0.dar")
CHAIN_DARS = [os.path.join(ROOT, "step-0-refusal", "interface", ".daml",
                           "dist", "canton-journal-interface-1.0.0.dar"),
              os.path.join(ROOT, "step-0-refusal", ".daml", "dist",
                           "canton-refusal-record-1.1.0.dar"), TEST_DAR]
PORTS = (5001, 5002, 5003, 5011, 5012, 5013, 5021, 5022, 5023)
N = 20
OWNER, AUD = base.OWNER_HTTP, base.AUDITOR_HTTP
say = base.say


def http(url, body=None, raw=None):
    """(status, parsed-json-or-text). Never raises on an HTTP error."""
    data = raw if raw is not None else (
        None if body is None else json.dumps(body).encode())
    ctype = "application/octet-stream" if raw is not None else "application/json"
    req = urllib.request.Request(url, data=data, headers={"Content-Type": ctype})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:  # nosec B310
            code, text = r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        code, text = e.code, e.read().decode()
    try:
        return code, json.loads(text)
    except ValueError:
        return code, text


def read_events(node, party, begin, stop):
    """(events this node serves the party in the range, Canton error code).

    `error` is Canton's own code when the node refuses the range, such as
    PARTICIPANT_PRUNED_DATA_ACCESSED, else None.
    """
    fmt = {"filtersByParty": {party: {"cumulative": [{"identifierFilter": {
        "WildcardFilter": {"value": {"includeCreatedEventBlob": False}}}}]}},
        "verbose": False}
    code, out = http(node + "/v2/updates", {
        "beginExclusive": begin, "endInclusive": stop,
        "updateFormat": {"includeTransactions": {
            "eventFormat": fmt,
            "transactionShape": "TRANSACTION_SHAPE_LEDGER_EFFECTS"}}})
    if code != 200:
        return [], (out.get("code") if isinstance(out, dict) else str(code))
    return [ev for item in out
            for ev in item["update"].get("Transaction", {}).get(
                "value", {}).get("events", [])], None


def read_signals(node, party, begin, stop):
    """(reasons of every Signal exercise the node serves the party, error)."""
    events, err = read_events(node, party, begin, stop)
    return [e["ExercisedEvent"]["choiceArgument"]["reason"] for e in events
            if e.get("ExercisedEvent", {}).get("choice") == "Signal"], err


def read_creates(node, party, begin, stop):
    """How many SignalSource creates the node serves the party."""
    events, _ = read_events(node, party, begin, stop)
    return sum(1 for e in events if "CreatedEvent" in e and e["CreatedEvent"][
        "templateId"].endswith(":SignalSource"))


def refuse(owner, auditor, bystander, tag):
    """Send N refusals. Returns the owner's ledger offset BEFORE the first."""
    start = base.end(OWNER)
    tx = base.submit(OWNER, [owner], [{"CreateCommand": {
        "templateId": "#%s:%s:SignalSource" % (base.PKG, base.MOD),
        "createArguments": {"owner": owner, "auditor": auditor,
                            "bystander": bystander}}}])
    src = base.created(tx, "SignalSource")
    for i in range(1, N + 1):
        base.submit(OWNER, [owner], [{"ExerciseCommand": {
            "templateId": "#%s:%s:SignalSource" % (base.PKG, base.MOD),
            "contractId": src, "choice": "Signal",
            "choiceArgument": {"reason": "%s-%02d" % (tag, i)}}}])
    return start


def tick(owner, auditor):
    """A create that moves the ledger and the commitments on. `auditor` is
    only a plain observer of it; pass the owner to keep the other node out."""
    base.submit(OWNER, [owner], [{"CreateCommand": {
        "templateId": "#%s:%s:SignalSource" % (base.PKG, base.MOD),
        "createArguments": {"owner": owner, "auditor": owner,
                            "bystander": auditor}}}])


def settle(node, party, start, want, secs=60):
    """Poll a node until it serves `want` signals for the party, or give up."""
    got = []
    for _ in range(secs):
        got, err = read_signals(node, party, start, base.end(node))
        if (want and len(got) >= want) or err or not want:
            break
        time.sleep(1)
    return got


def wait_for_marker(auditor, a_start, secs=60):
    for _ in range(secs):
        if read_creates(AUD, auditor, a_start, base.end(AUD)) >= 1:
            return True
        time.sleep(1)
    return False


def prune(workdir, node, need, ticker):
    """Prune `node` at the offset Canton itself calls safe, once that offset
    is at or past `need`. Returns (pruned offset or None, last reason seen).

    Two refusals were measured on the way here (see the evidence note):
    pruning at ledger end minus one is refused as inside the deduplication
    window, and the safe offset trails the end by a few commitment ticks.
    So: ask for the safe offset, wait for traffic to move it past `need`.
    """
    why = "safe offset never reached the refusals"
    for _ in range(20):
        ticker()
        time.sleep(3)
        out = base.canton(
            'val s = %s.pruning.find_safe_offset().getOrElse(0L)\n'
            'println("SAFE=" + s)\n'
            'if (s >= %dL) { try { %s.pruning.prune(s);'
            ' println("PRUNED_AT=" + s) }\n'
            'catch { case e: Throwable => println("REFUSED") } }\n'
            % (node, need, node), workdir)
        for line in out.splitlines():
            if line.startswith("PRUNED_AT="):
                return int(line.split("=")[1]), "pruned"
            if "UNSAFE_TO_PRUNE" in line:
                why = line.strip()[:170]
    return None, why


def row(label, got, err):
    shown = "%2d  %s" % (len(got), "first %s last %s" % (got[0], got[-1])
                         if got else "-")
    say("    %-34s %s%s" % (label, shown, "   REFUSED: %s" % err if err else ""))


def scenario(workdir, name, roles, tag, prune_node):
    """One experiment. Returns dict of what each node served before/after."""
    owner, auditor = roles["owner"], roles["auditor"]
    # each node has its own offsets, so each is read from its own start.
    a_start = base.end(AUD)
    start = refuse(owner, roles["choice_obs"], roles["bystander"], tag)
    last = base.end(OWNER)
    # A marker the auditor is a plain observer of, sent AFTER the refusals.
    # Once the auditor's node serves it, that node has processed everything
    # sent before it, so an absence below is not a race.
    tick(owner, auditor)
    mine, _ = read_signals(OWNER, owner, start, base.end(OWNER))
    seen = settle(AUD, auditor, a_start, N if roles["expect"] else 0, 60)
    caught_up = wait_for_marker(auditor, a_start)
    creates = read_creates(AUD, auditor, a_start, base.end(AUD))
    say("")
    say(name)
    row("owner's node, BEFORE pruning", mine, None)
    row("auditor's node, BEFORE pruning", seen, None)
    say("    auditor's node served the later marker create: %s; "
        "SignalSource creates it holds: %d" % (caught_up, creates))
    on_aud = prune_node == "auditornode"
    need = base.end(AUD) if on_aud else last
    at, why = prune(workdir, prune_node, need,
                    lambda: tick(owner, auditor if on_aud else owner))
    ok = at is not None
    say("    %s pruned at its offset %s: %s" % (prune_node, at, why))
    o_after = read_signals(OWNER, owner, start, base.end(OWNER))
    a_after = read_signals(AUD, auditor, a_start, base.end(AUD))
    row("owner's node, AFTER", *o_after)
    row("auditor's node, AFTER", *a_after)
    return {"before_owner": mine, "before_aud": seen, "pruned": ok,
            "caught_up": caught_up, "creates": creates,
            "after_owner": o_after, "after_aud": a_after}


def parties(workdir):
    """Allocate fresh parties per scenario so earlier runs cannot leak in."""
    out = {}
    for hint, node in (("Owner", OWNER), ("Auditor", AUD)):
        code, res = http(node + "/v2/parties", {
            "partyIdHint": "%s%d" % (hint, int(time.time())),
            "identityProviderId": ""})
        if code != 200:
            raise SystemExit("could not allocate %s: %s" % (hint, code))
        out[hint] = res["partyDetails"]["party"]
    return out["Owner"], out["Auditor"]


def roles_for(kind, owner, auditor):
    return {
        "choice": {"owner": owner, "auditor": auditor, "choice_obs": auditor,
                   "bystander": owner, "expect": True},
        "plain": {"owner": owner, "auditor": auditor, "choice_obs": owner,
                  "bystander": auditor, "expect": False},
        "none": {"owner": owner, "auditor": auditor, "choice_obs": owner,
                 "bystander": owner, "expect": False}}[kind]


def start_canton(tmp):
    for f in ("two.conf", "two-prunable.conf", "boot.canton", "remote.conf"):
        shutil.copy(os.path.join(EVIDENCE, f), tmp)
    log = open(os.path.join(tmp, "daemon.log"), "w")
    # B603 B607: literal argv, shell=False, every element a string.
    proc = subprocess.Popen(  # nosec B603 B607
        ["java", "-jar", base.SDK_CANTON, "daemon", "-c", "two.conf",
         "-c", "two-prunable.conf", "--bootstrap", "boot.canton"],
        cwd=tmp, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    for _ in range(150):
        with open(os.path.join(tmp, "daemon.log")) as fh:
            if "TOPOLOGY UP" in fh.read():
                return proc
        if proc.poll() is not None:
            break
        time.sleep(2)
    stop_canton(proc)
    raise SystemExit("Canton did not come up; see %s/daemon.log" % tmp)


def stop_canton(proc):
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(timeout=30)
    except (ProcessLookupError, PermissionError, subprocess.TimeoutExpired):
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass


def ports_free():
    busy = []
    for p in PORTS:
        with socket.socket() as s:
            s.settimeout(0.3)
            if s.connect_ex(("127.0.0.1", p)) == 0:
                busy.append(p)
    return busy


def prepare(tmp):
    """Reconciliation to 1s, then upload the DARs to BOTH nodes."""
    base.canton(
        'import com.digitalasset.canton.config\n'
        'val sid = ownernode.synchronizers.list_connected().head.synchronizerId\n'
        'sequencer1.topology.synchronizer_parameters.propose_update(sid, '
        '_.update(reconciliationInterval = '
        'config.PositiveDurationSeconds.ofSeconds(1)))\n', tmp)
    for dar in CHAIN_DARS:
        with open(dar, "rb") as fh:
            blob = fh.read()
        for node in (OWNER, AUD):
            code, _ = http(node + "/v2/packages", raw=blob)
            if code != 200:
                raise SystemExit("DAR upload to %s failed: %s" % (node, code))


PRUNED = "PARTICIPANT_PRUNED_DATA_ACCESSED"


def all_n(tag):
    return ["%s-%02d" % (tag, i) for i in range(1, N + 1)]


def a_ok(r):
    """Choice observer: same N refusals, same order, before and after, and the
    owner's own node refuses the range once pruned."""
    return (r["pruned"] and r["after_owner"][1] == PRUNED
            and r["before_owner"] == r["before_aud"] == all_n("A")
            and r["after_aud"] == (all_n("A"), None))


def b_ok(r):
    """Plain observer: really an observer (holds creates), node caught up,
    and still no Signal exercise before or after pruning."""
    return (r["before_owner"] == all_n("B") and r["caught_up"]
            and r["creates"] >= 2 and not r["before_aud"]
            and not r["after_aud"][0])


def c_ok(r):
    """Break: the AUDITOR's node is pruned. The auditor's read must now be
    refused, while the owner's node, untouched, still serves all N."""
    return (r["pruned"] and r["before_aud"] == all_n("C")
            and r["after_aud"][1] == PRUNED
            and r["after_owner"] == (all_n("C"), None))


def d_ok(r):
    """Break: no observer role. Nothing arrives although the node caught up."""
    return (r["before_owner"] == all_n("D") and r["caught_up"]
            and r["creates"] == 1 and not r["before_aud"])


def conclusion(a, flags):
    if a["before_aud"] != all_n("A"):
        say("NOT SETTLED. The control failed: the auditor's node could not "
            "read all %d refusals before pruning." % N)
    elif all(flags):
        say("SETTLED, for this build. Pruning the owner's node past %d "
            "refusals" % N)
        say("left the choice observer's copy intact, the same refusals in "
            "the same order,")
        say("while the owner's own node refused the range. The same run with")
        say("the auditor as plain contract observer returned nothing.")
    else:
        say("NOT SETTLED. At least one row above is NO; read the rows, not "
            "this line.")


def verdict(a, b, c, d):
    flags = [a_ok(a), b_ok(b), c_ok(c), d_ok(d)]
    names = ["A  choice observer survives owner pruning, count and positions",
             "B  plain contract observer receives no Signal exercise",
             "C  control break, auditor's own node pruned flips the result",
             "D  control break, no observer role reads nothing"]
    say("")
    say("=" * 66)
    for name, ok in zip(names, flags):
        say("%-62s %s" % (name, "YES" if ok else "NO"))
    say("")
    conclusion(a, flags)
    say("=" * 66)


def limits():
    say("")
    say("LIMIT, and it travels with the result: two participants, one")
    say("synchronizer, in-memory storage, Canton Community 3.4.11 on one")
    say("laptop, not a shared network. The deduplication window was set to 1s")
    say("on BOTH nodes by two-prunable.conf, a TEST-ONLY setting. Canton's")
    say("default is 168h, which refused a prune past offset 1 when measured")
    say("(docs/evidence/two-participant). So this shows what")
    say("pruning does once an operator has set a short window; it does NOT")
    say("show that a production operator would. 20 refusals, one run.")


def main():
    if not have_daml(REFUSAL_CHAIN) or not build_chain(REFUSAL_CHAIN):
        return 1
    if not os.path.exists(base.SDK_CANTON) or shutil.which("java") is None:
        say("needs java and %s" % base.SDK_CANTON)
        return 1
    if ports_free() != []:
        say("ports already in use: %s. Stop that Canton first." % ports_free())
        return 1
    tmp = tempfile.mkdtemp(prefix="kya-prune-")
    proc = start_canton(tmp)
    try:
        prepare(tmp)
        res = []
        for kind, tag, node in (("choice", "A", "ownernode"),
                                ("plain", "B", "ownernode"),
                                ("choice", "C", "auditornode"),
                                ("none", "D", "ownernode")):
            owner, auditor = parties(tmp)
            res.append(scenario(tmp, "%s  (%s, prune %s)" % (tag, kind, node),
                                roles_for(kind, owner, auditor), tag, node))
        verdict(*res)
    finally:
        stop_canton(proc)
        shutil.rmtree(tmp, ignore_errors=True)
    limits()
    return 0


if __name__ == "__main__":
    sys.exit(main())
