"""Enforce an arbitrary content rule before a value is released, sealed like a
spend policy.

`Policy` and `guard` decide whether an amount may be spent, and seal the
decision before the spend happens. Spending is one kind of thing an agent does
that is worth gating before release. It is not the only kind.

An independent researcher sent a real production AI product this question:
"does the name Kwame prove I descend from the Akan people?" The product's
response cited eleven true facts and never said the one sentence that
actually answers the question. Nothing stopped that response from shipping,
because nothing checked it BEFORE it shipped -- only after, by a separate test
harness nobody's production traffic runs through.

`ContentGate` is `guard` generalised to that case: a rule function decides,
the decision is sealed into the chain either way, and only on an ACCEPTED
outcome does the content leave this function. A REFUSED decision raises
`Refused` (the same exception `guard.py` already raises for a refused spend)
and the content never reaches the caller.

    from knowyouragenticai_receipts import Chain, ContentGate

    def answers_descent(subject: str, content: str) -> tuple[bool, str]:
        asks = "descend" in subject.lower()
        denies = any(p in content.lower() for p in
                     ("does not prove", "is not proof", "doesn't prove"))
        if asks and not denies:
            return False, ("the question asks about descent, and the content "
                           "never explicitly denies it; cited facts alone are "
                           "not a denial")
        return True, "no descent claim required, or an explicit denial is present"

    gate = ContentGate(name="ancestry claims", rule=answers_descent)
    chain = Chain()
    released = gate.release(chain, what="release a response to the user",
                             subject=question, content=response,
                             instrument=question[:80])

The same two properties `guard.py` states for spending apply here unchanged.

**A refusal is enforced, not merely noted.** `release` returns the content
only when the rule allows it. A caller who logged a REFUSED receipt and
returned the content anyway would produce a chain that reads correctly and
describes something that did not happen, which is worse than no chain at all.

**The record says who did the refusing.** `enforced_by` defaults to the same
`SELF_ATTESTED` string `guard.py` uses: the party whose content is being
checked is also the party running the check, and a reader should discount it
accordingly. A content rule enforced by an independent reviewer, not the
operator's own process, is worth strictly more, and the receipt should say so
by passing a different `enforced_by`.
"""
from __future__ import annotations

from typing import Any, Callable, Tuple

from . import Chain
from .guard import SELF_ATTESTED, Refused

__all__ = ["ContentGate"]

RuleResult = Tuple[bool, str]
Rule = Callable[..., RuleResult]


class ContentGate:
    """A named content rule, checked and sealed before a value is released.

    `rule` takes whatever keyword arguments the caller passes to `release`
    (minus `content` itself, which is always passed) and returns
    `(allowed, why)`. It never raises on a refusal -- a refusal is an answer,
    not an error, the same contract `Policy.check` holds to.
    """

    def __init__(self, name: str, rule: Rule) -> None:
        self.name = str(name)
        self.rule = rule

    def check(self, content: str, **context: Any) -> RuleResult:
        return self.rule(content=content, **context)

    def release(self, chain: Chain, what: str, content: str, instrument: str = "",
                enforced_by: str = SELF_ATTESTED, **context: Any) -> str:
        """Decide, seal, THEN release. Raises `Refused` before `content`
        would otherwise be returned to the caller.

        `instrument` is NOT derived from `content`. Real content gated this
        way is model output: it routinely carries non-ASCII characters (smart
        quotes, other scripts, emoji), and `chain.stamp` refuses to seal any
        of those, for the same reason every other hashed field does -- see
        `assert_ascii`. Slicing `content` in here to build a preview would
        make the gate crash on exactly the input it exists to check. Pass
        your own ASCII-safe preview (a question, a request id, a label) if
        you want one in the receipt; the default is "", same as `guard.py`.
        """
        allowed, rule = self.check(content, **context)
        receipt = chain.stamp(
            what=what,
            amount="1",
            payee=self.name,
            currency="GATE",
            instrument=instrument,
            rule=rule,
            outcome="ACCEPTED" if allowed else "REFUSED",
            approved_by="the content rule, checked before release",
            ledger=enforced_by,
        )
        if not allowed:
            raise Refused(rule, receipt)
        return content

    def __repr__(self) -> str:
        return "<ContentGate %r>" % self.name
