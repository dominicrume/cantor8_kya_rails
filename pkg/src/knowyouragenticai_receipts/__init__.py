"""The evidence layer that sits under an agent platform.

A platform decides what an agent may do. This records what it was REFUSED, and
seals it so the other side can check without trusting whoever ran the agent.

Most audit logs record what happened. The artefact anyone checking your system
actually asks for is the opposite: **what was attempted and stopped.** And a
log written by the party being checked can be edited afterwards, so each entry
here is sealed to the one before it. Change any entry and every seal after it
breaks.

    from knowyouragenticai_receipts import Chain

    chain = Chain()
    chain.stamp(what="payout to supplier", amount="10.0", payee="Chidi",
                rule="inside the cap", outcome="ACCEPTED",
                approved_by="principal", ledger="production")
    chain.stamp(what="payout to an unknown account", amount="5.0",
                payee="Stranger", rule="payee is not on the allow-list",
                outcome="REFUSED", approved_by="principal", ledger="production")

    chain.verify()          # (True, 0)
    chain.head              # the one value that stands for the whole chain

Check a file without writing any code:

    python -m knowyouragenticai_receipts verify receipts.json
    python -m knowyouragenticai_receipts selftest      # prove this build matches the spec

The format is specified in full in SPEC.md, in about a page, and is roughly
twenty lines to implement in any language.

WHAT THIS DOES NOT DO, said here because a format that oversells itself is
worse than none:

  * It is not signed. It proves internal consistency, not origin -- anyone can
    produce a valid chain saying anything, and a forged one verifies. Bind the
    final seal to something you do not control if origin matters. The reference
    application publishes it on a Canton ledger.
  * It does not prove a rule was enforced. `rule` is a string. The guarantee
    comes from wherever the decision was actually made.
  * It makes editing detectable, not deletion. Publish the head somewhere else
    if discarding the whole chain matters.

Zero dependencies: the whole format is `json` and `hashlib`. A dependency here
would be a dependency in everyone's audit trail.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from typing import Any, Iterable, Mapping, Sequence

__version__ = "1.7.0"
MAX_AGENT_REF = 256
__all__ = ["canonical", "seal", "outcome_digest", "verify", "assert_ascii", "Chain",
           "head_pin", "check_pins",
           "NonAsciiInReceipt", "BrokenChain", "ApprovalRequired",
           "VALID_DOOR_TYPES", "VALID_APPROVAL_STATUSES", "GENESIS",
           "Policy", "PolicyError", "guard", "attempt", "Refused", "ContentGate",
           "check_cap", "WITHIN_CAP", "VIOLATION", "CANNOT_CHECK",
           "delegation_ref", "is_delegation_ref",
           "assurance", "SELF_ATTESTED", "ANCHORED", "LEDGER_RECORDED",
           "disclose", "check_disclosure", "refusals_only", "what_this_reveals",
           "mcp"]

GENESIS = "GENESIS"

# SPEC 6i. "two_way" is reversible (an analyst can catch a mistake on review);
# "one_way" is consequential (closing an alert, moving money, disabling an
# account) and gates on ApprovalRequired. Absent entirely, a receipt carries
# neither field and is unclassified -- not failed, flagged, like every field
# this format added after 1.0.
VALID_DOOR_TYPES = ("two_way", "one_way")
VALID_APPROVAL_STATUSES = ("pending", "approved", "rejected")


class NonAsciiInReceipt(ValueError):
    """A hashed field carried a character outside ASCII.

    Raised before sealing, never after. Python escapes non-ASCII to \\uXXXX and
    JavaScript's JSON.stringify emits the raw character, so the same receipt
    would seal to two different hashes and the chain would verify in one
    language and go red in the other.
    """


class BrokenChain(ValueError):
    """Refusing to append to a chain that does not verify.

    Extending a chain whose history has been altered produces more entries that
    look correct on their own while resting on something that is not. The break
    must be dealt with, not built on.
    """


class ApprovalRequired(ValueError):
    """Refusing to seal a one-way-door receipt with no valid approval behind it.

    A two-way door (SPEC: `door_type="two_way"`) is reversible, so it seals with
    nothing extra -- a mistake there is caught on review. A one-way door is not:
    closing an alert, moving money, disabling an account. For those, `stamp()`
    takes one of two shapes, and refuses anything else:

      * an APPROVAL receipt: `door_type="one_way"`, `approval_status` set to
        "pending", "approved" or "rejected", no `approval_ref`. This is the
        record of a decision, written under `approved_by` like every receipt.
      * an ACTION receipt: `door_type="one_way"`, `approval_ref` pointing at the
        `n` of an earlier receipt in THIS chain. That receipt must itself be
        `door_type="one_way"` with `approval_status="approved"`, or this raises.

    There is no "auto_approved": a two-way door needs no approval field at all,
    and a one-way door is never approved by default, so the value never had a
    use -- silently accepting it would have let a one-way action skip the gate
    by naming the one status this chain cannot check.

    This checks a POINTER exists and says "approved", the same self-attested
    guarantee as the rest of the format (SPEC 6a): it proves a decision was
    sealed into this chain before the action was, not that the decision was the
    right one, or made by someone with the authority to make it.
    """


def _check_door_classification(receipts: Sequence[Any], door_type: str,
                                approval_status: str,
                                approval_ref: int | None) -> None:
    """SPEC 6i. Raise ApprovalRequired or ValueError, or do nothing.

    Pulled out of `stamp()` because this validation, not the rest of stamping
    a receipt, is what pushes that function over the complexity ceiling
    (tests/complexity_lint.py) -- the two are independent concerns and
    splitting this one out costs nothing stamp() needs.
    """
    if door_type and door_type not in VALID_DOOR_TYPES:
        raise ValueError("door_type must be one of %r, got %r"
                         % (VALID_DOOR_TYPES, door_type))
    if approval_status and approval_status not in VALID_APPROVAL_STATUSES:
        raise ApprovalRequired(
            "approval_status must be one of %r, got %r. There is no "
            "\"auto_approved\": see ApprovalRequired.__doc__."
            % (VALID_APPROVAL_STATUSES, approval_status))
    if door_type == "one_way":
        if approval_ref is not None and approval_status:
            raise ApprovalRequired(
                "a one-way stamp is either the decision (approval_status, "
                "no approval_ref) or the action it gates (approval_ref, no "
                "approval_status), never both on the same receipt.")
        if approval_ref is None and not approval_status:
            raise ApprovalRequired(
                "door_type=\"one_way\" requires either approval_status "
                "(this receipt IS the decision) or approval_ref (this "
                "receipt is the action an earlier decision approved). "
                "Neither was given, so nothing is sealed.")
        if approval_ref is not None:
            gate = None
            if isinstance(approval_ref, int) and 1 <= approval_ref <= len(receipts):
                gate = receipts[approval_ref - 1]
            if (gate is None or gate.get("door_type") != "one_way"
                    or gate.get("approval_status") != "approved"):
                raise ApprovalRequired(
                    "approval_ref=%r does not point at an earlier, sealed "
                    "door_type=\"one_way\" receipt with "
                    "approval_status=\"approved\" in this chain. No "
                    "approval, no seal." % (approval_ref,))
    elif approval_status or approval_ref is not None:
        raise ApprovalRequired(
            "approval_status and approval_ref only apply to "
            "door_type=\"one_way\"; this stamp is %r."
            % (door_type or "unclassified",))


def canonical(obj: Any) -> str:
    """The exact bytes that get hashed: sorted keys, no spaces, ASCII-escaped."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def seal(body: Mapping[str, Any], prev: str) -> str:
    """sha256(canonical(body) + prev), lowercase hex.

    `body` is the receipt without its own `seal` key. `prev` is the previous
    receipt's seal, or GENESIS for the first.
    """
    return hashlib.sha256((canonical(body) + prev).encode()).hexdigest()


def outcome_digest(receipts: Sequence[Any]) -> str:
    """One hash over every entry's position and outcome, in order.

    SPEC 6c. This exists because of the one hole SPEC 6b could not close.

    A disclosure shows refusals and withholds the accepted payments. A
    withheld entry still declares its outcome, because ALWAYS_SHOWN says so,
    but that declaration is the producer's word: the body is gone, so nothing
    can contradict it. A producer who wanted to hide a refusal would not
    withhold it and label it REFUSED, which `disclosing` already catches.
    They would withhold it and label it ACCEPTED, and no check in 6b sees
    that. The reader is left asking the only question an auditor ever asks
    about a population of exceptions: how do I know this is all of them?

    A hash chain answers sequence integrity. It does not answer this, because
    the seal of a withheld entry is computed over a body the reader never sees.

    So the outcomes get their own digest, with the same shape as `seal`:
    sha256(canonical(step) + previous). It is computed over the FULL chain as
    the chain is written, and it collapses every outcome into one value.

    What it is worth, stated precisely, because this is easy to overclaim:

      * On its own it proves nothing. The producer generates the disclosure
        and could recompute this digest over the same lie. Said plainly here
        so nobody reads the field and assumes more.
      * Its value is that it makes NON-EQUIVOCATION ANCHORABLE. Before this there
        was one value worth pinning to an origin the producer does not
        control, the chain head, and pinning it proved the chain had not been
        swapped. It said nothing about the outcome labels on withheld
        entries. Now one anchored value covers both, at the cost of one hash
        per receipt.
      * It does NOT prove the set is all of them. A producer who never
        writes a receipt for a refused attempt leaves a chain that is
        internally perfect and a digest that verifies: there is no gap to
        find, because the entry was never there. This is write-time
        omission, it is a different claim from non-equivocation, and the
        two were run together under the word "completeness" when this
        landed. Only an independent co-signer closes it, so that omitting
        the record and performing the action are the same transaction.

    So: anchor the pair, or this field is decoration.
    """
    digest = GENESIS
    for index, r in enumerate(receipts, 1):
        # Spelled out rather than str(r.get("outcome", "")): a missing
        # outcome is "" in Python and a null one would be "None", while
        # JavaScript would say "null". Two implementations disagreeing on
        # one absent field is exactly the drift the vectors exist to stop.
        raw = r.get("outcome") if isinstance(r, Mapping) else None
        step = {"n": _position(r, index),
                "outcome": "" if raw is None else str(raw)}
        digest = hashlib.sha256(
            (canonical(step) + digest).encode()).hexdigest()
    return digest


def _non_ascii_field(value: Any) -> bool:
    """Is there a character above 0x7E anywhere in here, however deeply nested?

    Nested values used to be skipped, so {"what": "Pay \\u20a6500"} was rejected
    and {"what": {"note": "Pay \\u20a6500"}} was not. Every implementation
    escapes nested strings consistently, so nothing sealed wrongly -- but the
    rule did not do what its own name said.
    """
    if isinstance(value, str):
        return not value.isascii()
    if isinstance(value, Mapping):
        return any(_non_ascii_field(k) or _non_ascii_field(v)
                   for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return any(_non_ascii_field(v) for v in value)
    return False


def _first_non_ascii(d: Mapping[str, Any]) -> tuple[str | None, Any]:
    for key, value in d.items():
        if _non_ascii_field(key) or _non_ascii_field(value):
            return key, value
    return None, None


def assert_ascii(d: Mapping[str, Any]) -> None:
    """Raise NonAsciiInReceipt if any key or value, at any depth, is not ASCII."""
    field, value = _first_non_ascii(d)
    if field is None:
        return
    text = value if isinstance(value, str) else canonical(value)
    bad = [c for c in text if not c.isascii()]
    raise NonAsciiInReceipt(
        "field %r contains %s, which would seal differently in another "
        "language. Render symbols at display time, not inside the seal."
        % (field, ", ".join(repr(c) for c in bad[:3])))


def _position(r: Any, index: int) -> int:
    """Where a receipt is, for reporting: its own `n` when that is usable, and
    otherwise its 1-based place in the list. A receipt too damaged to carry a
    number still has to be locatable."""
    if isinstance(r, Mapping) and isinstance(r.get("n"), int):
        return int(r["n"])
    return index


SELF_ATTESTED = "self-attested"
ANCHORED = "anchored"
# Both findings, not one: the head is pinned to an origin the producer does not
# control, AND every refusal was found on a ledger. Anchoring alone fixes the
# chain so it cannot be swapped later; it says nothing about whether a refusal
# in it ever happened. Finding the refusals alone leaves the chain itself
# substitutable. The level that means something needs both.
LEDGER_RECORDED = "ledger-recorded"


def assurance(receipts: Sequence[Any], anchor_confirmed: bool = False,
              refusals_confirmed: bool = False) -> str:
    """What this chain has actually established — computed, never read.

    SPEC 6a. A chain that holds proves nothing was edited. It does not prove
    who decided, and saying "verified" for both tells the reader something
    false about the second in the strongest word the format has.

    The level is DERIVED. Nothing in the document can raise it, because a level
    a producer could write down is a level a producer could assert into being,
    and the format would then record the over-claim rather than prevent it.
    `ledger` may read "Canton DevNet, an independent validator refused this" in
    a chain no ledger ever saw; every seal still verifies, and this still
    returns `self-attested`.

    `anchor_confirmed` is the reader's own finding, obtained outside the file —
    the head seal and receipt count checked against an origin the producer does
    not control. It is a parameter and not a field for exactly that reason.

    `refusals_confirmed` is the same kind of finding, about the other half.
    KyaMandate.TryCharge writes each refusal to Canton as a ChargeRefused
    contract, and a receipt can carry that contract id in `ledger_ref`. A
    reader who queried the ledger and found every refusal there, with the rule
    and the time the receipt claims, passes True. Nothing in the file can set
    it, for the same reason nothing in the file can set `anchor_confirmed`.

    There is still no `ledger-enforced` level. `LEDGER_RECORDED` says a reader
    found these refusals on a ledger, which is a fact about records. Whether
    the fence would have stopped the payment had the record not been written is
    a fact about code, and no commitment scheme reaches it.
    """
    ok, _bad = verify(receipts)
    if not ok:
        return "unverified"
    if refusals_confirmed and anchor_confirmed:
        return LEDGER_RECORDED
    return ANCHORED if anchor_confirmed else SELF_ATTESTED


def verify(receipts: Sequence[Any]) -> tuple[bool, int]:
    """(True, 0) if the chain holds, else (False, where it first fails).

    NEVER RAISES. This is the function you point at a file someone else gave
    you, so malformed input is an answer, not an exception: a list of nulls, a
    list of strings, a receipt missing its seal, all come back as a verdict.
    It used to raise AttributeError on any of those.

    The position is the receipt's own `n` when that is a usable integer, and
    otherwise its 1-based place in the list -- so a receipt too damaged to
    carry a number still gets located.
    """
    prev = GENESIS
    for index, r in enumerate(receipts, start=1):
        where = _position(r, index)
        if not isinstance(r, Mapping):
            return False, where
        body = {k: v for k, v in r.items() if k != "seal"}
        try:
            expected = seal(body, prev)
        except (TypeError, ValueError):
            return False, where          # unserialisable content is not a receipt
        if r.get("prev") != prev or r.get("seal") != expected:
            return False, where
        prev = r["seal"]
    return True, 0


def head_pin(receipts: Sequence[Any]) -> dict[str, Any]:
    """The pin for a chain as it stands: how many receipts, and the final seal.

    SPEC 6f. Keep it somewhere the chain's writer cannot reach. A chain that
    holds proves nothing inside it was edited; it cannot prove it is the same
    chain as yesterday, because a fresh valid chain verifies too. A pin can.
    """
    return {"n": len(receipts),
            "seal": receipts[-1]["seal"] if receipts else GENESIS}


def check_pins(receipts: Sequence[Any], pins: Sequence[Any]) -> tuple[bool, str]:
    """(True, "") if the chain still contains every pin it was ever given.

    NEVER RAISES. The chain must verify, and for each pin the receipt in place
    n must carry exactly the pinned seal. Extending a chain keeps every pin
    true. Deleting and restarting, truncating, or replacing history with a
    different valid chain makes at least one pin false, and the reason says
    which. A pin cannot say who changed it, only that it changed.
    """
    ok, bad = verify(receipts)
    if not ok:
        return False, "the chain itself does not verify (receipt %s)" % bad
    for pin in pins:
        why = _pin_problem(receipts, pin)
        if why:
            return False, why
    return True, ""


def _pin_well_formed(pin: Any) -> bool:
    if not isinstance(pin, Mapping):
        return False
    n = pin.get("n")
    return (isinstance(n, int) and not isinstance(n, bool) and n >= 0
            and isinstance(pin.get("seal"), str))


def _pin_problem(receipts: Sequence[Any], pin: Any) -> str:
    """Why one pin is false against a chain that verifies, or "" if it holds."""
    if not _pin_well_formed(pin):
        return "a pin is malformed: %r" % (pin,)
    n = pin["n"]
    if n > len(receipts):
        return ("truncated or restarted: the chain has %d receipts "
                "and a pin saw %d" % (len(receipts), n))
    actual = receipts[n - 1]["seal"] if n else GENESIS
    if actual != pin["seal"]:
        return ("replaced: receipt %d does not carry the sealed "
                "head a pin recorded" % n)
    return ""


class Chain:
    """An append-only list of sealed receipts."""

    def __init__(self, receipts: Iterable[Mapping[str, Any]] | None = None,
                 approved_by: str = "", ledger: str = "") -> None:
        """`approved_by` and `ledger` are set once, here, because they describe
        the desk rather than the payment. Recording ten payments should not
        mean repeating who authorised them ten times."""
        self.receipts: list[dict[str, Any]] = [dict(r) for r in (receipts or [])]
        self.approved_by = approved_by
        self.ledger = ledger
        # How many leading receipts have already been checked. `stamp` used to
        # verify the WHOLE chain on every append, which is O(n^2): fine at two
        # thousand receipts, minutes at a hundred thousand, and an agent in a
        # loop reaches a hundred thousand. Only the unchecked tail is verified
        # now. The guarantee is unchanged for anything this class wrote; what
        # it no longer catches is an entry mutated in place AFTER it was
        # verified, and `verify(chain.receipts)` -- which always checks
        # everything -- is the answer to that.
        self._checked = 0
        # ...but a prefix is only trustworthy if nobody reached in and edited
        # it, and detecting that costs a full pass. So the full pass still
        # happens -- just not on every append. Below `_full_at` every stamp
        # verifies everything, which is the old guarantee at the sizes almost
        # every chain reaches; above it the threshold doubles, so the total
        # stays linear instead of quadratic and an edit is still caught within
        # one doubling rather than never.
        self._full_at = 64

    def allowed(self, what: str, amount: str, currency: str, payee: str,
                rule: str, **kw: Any) -> dict[str, Any]:
        """Record a payment that went through, and why it was allowed."""
        return self.stamp(what=what, amount=amount, currency=currency,
                          payee=payee, rule=rule, outcome="ACCEPTED", **kw)

    def refused(self, what: str, amount: str, currency: str, payee: str,
                rule: str, **kw: Any) -> dict[str, Any]:
        """Record a payment that was STOPPED, and what stopped it.

        This is the half an ordinary log throws away, and the half anyone
        checking your system actually asks about.
        """
        return self.stamp(what=what, amount=amount, currency=currency,
                          payee=payee, rule=rule, outcome="REFUSED", **kw)

    def stamp(self, what: str, amount: str, currency: str, payee: str,
              rule: str, outcome: str, approved_by: str | None = None,
              ledger: str | None = None, instrument: str = "",
              at: str | None = None, ledger_ref: str = "",
              agent_ref: str = "",
              audit: Mapping[str, Any] | None = None,
              door_type: str = "", approval_status: str = "",
              approval_ref: int | None = None) -> dict[str, Any]:
        """Append one receipt and return it.

        Most of the time you want `allowed()` or `refused()` instead; this is
        the full-control version.

        `currency` is REQUIRED. It used to default to "CC" -- Canton Coin --
        so anyone recording dollars sealed them as Canton Coin, permanently and
        silently. A currency nobody chose is worse than an argument nobody
        wanted to type.

        `amount` must be a STRING. A float that survives one language's JSON
        encoder is not a float that survives all of them, and the seal computed
        over "1.0" is not the seal computed over "1". Passing 1/3 used to be
        accepted and silently stored as "0.3333333333333333".

        Refuses to append to a chain that does not verify (BrokenChain). That
        costs a full verification per stamp -- about 10ms per 2000 receipts --
        and the alternative is writing new entries on top of a broken history.

        `ledger_ref` is where a reader goes to check this entry against
        something we did not write. For a refusal recorded by
        KyaMandate.TryCharge it is the ChargeRefused contract id.

        It is deliberately NOT a level, a flag, or anything that reads as
        proof. A producer writes this field, so on its own it is worth exactly
        as much as the rest of the receipt: nothing beyond the producer's word.
        What it buys is that the word is now CHECKABLE, because it names a
        specific contract on a specific ledger that either exists with this
        rule and this time, or does not. `assurance()` still returns
        self-attested for a chain full of these, and only a reader who went and
        looked can raise it. That asymmetry is the whole of SPEC 6a and this
        field does not get an exception from it.

        `audit` is an optional mapping sealed into the receipt alongside every
        other field. It lets a receipt for work an agent PRODUCED carry the
        measured quality of that work -- a code-quality reading, the tool and
        version that produced it, a hash of the full report -- inside the same
        seal, so altering the recorded quality breaks the chain exactly as
        altering the amount would. Present only when supplied, so a chain that
        never uses it seals byte-for-byte as before. Self-attested like every
        field, and ASCII, for the reason assert_ascii gives.

        `door_type` (SPEC 6i) marks a receipt "two_way" (reversible, review
        catches a mistake) or "one_way" (consequential: a payment, closing an
        alert, disabling an account). Leave it unset for anything in between --
        unclassified is flagged, not failed, same as a chain from before this
        field existed.

        A "one_way" stamp takes exactly one of two shapes, and raises
        ApprovalRequired for anything else:
          * `approval_status` set ("pending", "approved" or "rejected"), no
            `approval_ref`: this receipt IS the decision, under `approved_by`.
          * `approval_ref` set to the `n` of an earlier receipt in this same
            chain: this receipt is the ACTION the decision gates, and that
            earlier receipt must be `door_type="one_way"` with
            `approval_status="approved"`, or this call raises and nothing is
            sealed. There is no "auto_approved" -- see ApprovalRequired.
        """
        if not isinstance(amount, str):
            raise TypeError(
                "amount must be a string, got %s. A number here would be "
                "re-formatted differently by different JSON encoders and the "
                "seal would not survive the trip. Pass \"%s\"."
                % (type(amount).__name__, amount))
        ok, bad = (self.verify() if len(self.receipts) < self._full_at
                   else self._verify_tail())
        if not ok:
            raise BrokenChain(
                "receipt %s does not verify, so this chain cannot be extended. "
                "Deal with the break rather than building on it." % bad)

        if agent_ref and (not isinstance(agent_ref, str) or len(agent_ref) > MAX_AGENT_REF):
            raise ValueError("agent_ref must be a string of at most %d characters"
                             % MAX_AGENT_REF)

        _check_door_classification(self.receipts, door_type, approval_status,
                                    approval_ref)

        r = self._body(what, amount, currency, payee, rule, outcome,
                       approved_by, ledger, instrument, at, ledger_ref, agent_ref,
                       audit, door_type, approval_status, approval_ref)
        assert_ascii(r)                       # before sealing, never after
        r["seal"] = seal(r, r["prev"])
        self.receipts.append(r)
        return r

    def _body(self, what: str, amount: str, currency: str, payee: str,
              rule: str, outcome: str, approved_by: str | None,
              ledger: str | None, instrument: str, at: str | None,
              ledger_ref: str, agent_ref: str = "",
              audit: Mapping[str, Any] | None = None,
              door_type: str = "", approval_status: str = "",
              approval_ref: int | None = None) -> dict[str, Any]:
        """The receipt's fields, before it is sealed.

        Split out of stamp() when the optional ledger_ref pushed that function
        one branch over the complexity ceiling. The checks stay there and the
        shape lives here, which is the right seam anyway: stamp() is about
        whether this receipt may be written, this is about what it says.
        """
        r: dict[str, Any] = {
            "n": len(self.receipts) + 1, "what": what, "amount": amount,
            "payee": payee, "currency": currency, "instrument": instrument,
            "rule": rule, "outcome": outcome,
            "approved_by": self.approved_by if approved_by is None else approved_by,
            "ledger": self.ledger if ledger is None else ledger,
            "at": at or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "prev": self.receipts[-1]["seal"] if self.receipts else GENESIS,
        }
        # Present only when there is one. An empty `ledger_ref` on every
        # receipt would change the canonical form of every chain ever sealed,
        # including the conformance vectors and the reference receipts.js, and
        # a format change is not something to do as a side effect of adding an
        # optional field. Canonicalisation sorts whatever keys are there, in
        # every implementation, so an occasional extra key needs no new rule.
        if ledger_ref:
            r["ledger_ref"] = ledger_ref
        # SPEC 6e. A pointer at the identity the agent acted under (a DID, an Agent
        # Passport id, an OAuth client id). Written by the producer, present only
        # when there is one, and it establishes nothing: it is an address, not evidence.
        if agent_ref:
            r["agent_ref"] = agent_ref
        # Present only when there is one, like ledger_ref and agent_ref. It carries
        # the measured quality of work an agent produced (a code-quality reading and
        # a hash of the full report) under the same seal, so altering the recorded
        # quality breaks the chain. Self-attested: an address to re-run, not proof.
        if audit:
            r["audit"] = dict(audit)
        # SPEC 6i. Present only when there is one, like the three fields above:
        # a chain that never classifies a door seals byte-for-byte as it did
        # before this existed. approval_ref is an int, not a string, because it
        # names a position in THIS chain (`n`), not an address outside it.
        if door_type:
            r["door_type"] = door_type
        if approval_status:
            r["approval_status"] = approval_status
        if approval_ref is not None:
            r["approval_ref"] = approval_ref
        return r

    def verify(self) -> tuple[bool, int]:
        """Check every receipt, always. The full pass, unconditionally."""
        ok, bad = verify(self.receipts)
        self._checked = len(self.receipts) if ok else 0
        if ok and len(self.receipts) >= self._full_at:
            self._full_at = max(self._full_at * 2, len(self.receipts) * 2)
        return ok, bad

    def _verify_tail(self) -> tuple[bool, int]:
        """Check only what has not been checked before.

        Each receipt's seal covers its own body plus the previous seal, so a
        prefix that verified once still verifies -- unless somebody reached in
        and edited it, which `verify()` is for.
        """
        if self._checked > len(self.receipts):
            self._checked = 0                      # entries were removed
        prev = (self.receipts[self._checked - 1]["seal"]
                if self._checked else GENESIS)
        for index in range(self._checked, len(self.receipts)):
            r = self.receipts[index]
            body = {k: v for k, v in r.items() if k != "seal"}
            if r.get("prev") != prev or seal(body, prev) != r.get("seal"):
                self._checked = 0
                return False, _position(r, index + 1)
            prev = r["seal"]
        self._checked = len(self.receipts)
        return True, 0

    def save(self, path: str) -> str:
        """Write the chain where somebody else can check it.

        Verifies first: a file this class wrote should never be one it would
        refuse to read back, and finding that out at write time is cheaper for
        everyone than finding it out on the verifier page.
        """
        ok, bad = self.verify()
        if not ok:
            raise BrokenChain(
                "receipt %s does not verify. Refusing to write a chain that "
                "will fail the moment anyone checks it." % bad)
        tmp = f"{path}.tmp.{os.getpid()}"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.receipts, f, indent=2)
            f.write("\n")
        os.replace(tmp, path)
        return path

    @classmethod
    def load(cls, path: str, **kw: Any) -> "Chain":
        """Read a chain back, and refuse it if it does not hold.

        Loading without checking would let a tampered file be extended, and
        every receipt appended afterwards would be sealed onto a lie.
        """
        with open(path, "r", encoding="utf-8") as f:
            receipts = json.load(f)
        if not isinstance(receipts, list):
            raise BrokenChain(
                "%s does not contain a list of receipts." % path)
        chain = cls(receipts, **kw)
        ok, bad = chain.verify()
        if not ok:
            raise BrokenChain(
                "%s does not verify: receipt %s. It has been edited since it "
                "was written." % (path, bad))
        return chain

    @property
    def head(self) -> str:
        """The final seal: the one value that stands for the whole chain."""
        return self.receipts[-1]["seal"] if self.receipts else GENESIS

    def __len__(self) -> int:
        return len(self.receipts)

    def __repr__(self) -> str:
        ok, bad = self.verify()
        state = "verified" if ok else "BROKEN at %s" % bad
        head = self.head[:8] + "..." if self.receipts else GENESIS
        return "<Chain %d receipts, head %s, %s>" % (len(self.receipts), head, state)


# At the bottom, deliberately: policy.py and guard.py import Chain from this
# module, so importing them any earlier would resolve against a module that is
# only half defined.
from .policy import Policy, PolicyError          # noqa: E402
from .guard import Refused, attempt, guard       # noqa: E402
from .content_gate import ContentGate            # noqa: E402
from .capcheck import (                          # noqa: E402
    CANNOT_CHECK, VIOLATION, WITHIN_CAP, check_cap)
from .delegation import delegation_ref, is_delegation_ref   # noqa: E402
from .disclose import (                          # noqa: E402
    check_disclosure, disclose, refusals_only, what_this_reveals)
