# Credit

This repository was built in the open, on the Canton Developer Forum, and the people who
corrected or shaped it are named here by handle, with the date, the thread, what they found
or proposed, and what it became. Scattered mentions of the same seven people already exist in
code comments across this repo (`Preimage.daml`, `Journal.daml`, `Attempt.daml`, `Sharded.daml`,
`SPEC.md`, `STATUS.md`, `CHANGELOG.md`); this file is the one place that lists all of them
together, in order.

The rule behind this file: a correction is credited when it is built, not before, and the
credit says exactly what was suggested and exactly what shipped, so neither side is overstated.

---

## Federico_Rodriguez, Canton Community Tech Partner
**[forum.canton.network/t/9114](https://forum.canton.network/t/9114), September 2026**

Read the design, found that application-written receipts cannot prove completeness on their
own, and specified the fix: name the pattern `RejectedAttempt`, and the record the pattern
does not close on its own. All three (the name, the fix, the limit) are in `Refusal.daml` and
`Journal.daml`.

## Arpit Karnatak, Vacuumlabs
**[forum.canton.network/t/9084](https://forum.canton.network/t/9084), 18 October 2026**

Raised the sharpest objection made to this design: a revert that happens after a check passes
loses the attempt entirely, because nothing on the ledger recorded it before the revert. He was
right. `Attempt.daml`'s two-phase shape, and `JournalTest.daml`'s test for exactly this case,
exist because of this.

## PREDGE
**[forum.canton.network/t/9114](https://forum.canton.network/t/9114), 21 October 2026, and post 16, topic 9114, 13 November 2026**

Corrected a signatory-versus-observer claim this repo had gotten wrong, which `Journal.daml`
now reflects. Separately named the real cost of sharding under contention (`Sharded.daml`), and
answered a choice-observer question tonozzibeverley953 had raised, which is now
`ChoiceObserverTest.daml`.

## Georgi Radev, LimeChain
**[forum.canton.network/t/9323](https://forum.canton.network/t/9323), 27 October and 4 November 2026**

Found, on 27 October, that a guardian sitting on a choice's signatory line does not gate a
choice the owner controls alone, which added a second conformance requirement to the
specification and `testAnOwnerControlledChoiceStillBypassesTheJournal`. Found, on 4 November,
that distinct node identifiers on a ledger do not prove distinct operators, which split the
independence claim in `SPEC.md` section 6d in two: what a reader can check (who was named)
versus what stays an off-ledger assertion (who actually ran the node).

## tonozzibeverley953
**[forum.canton.network/t/9114](https://forum.canton.network/t/9114), post 15, 11 November 2026, and [topic 9323](https://forum.canton.network/t/9323), 13 November 2026**

Asked whether the auditor's own copy of a record survives pruning, which became
`tools/does_the_auditors_copy_survive.py`. Two days later, on the independence question Georgi
Radev had opened, proposed the remedy: tie an independence claim to a specific topology
snapshot's hash, time and validity interval, so it cannot float free of the configuration it
described. That is `SPEC.md` section 6d as it stands today.

## pmjpawelec, Canton Community Tech Partner
**[forum.canton.network/t/9505](https://forum.canton.network/t/9505), 23 November 2026**

Answered the owner's commitment problem (how does the ledger check a hash without the auditor
seeing what it hides?) by proposing subtransaction privacy: a contract whose choice takes the
plaintext, created without the auditor present, so Canton computes the hash on ledger and only
the audit record carrying the hash is made visible again.

## michaelwhite
**[forum.canton.network/t/9505](https://forum.canton.network/t/9505), 24 November 2026**

Answered the same problem from the other side, with the exact shape that shipped: a
`Commitment` visible to the auditor carrying only the hash; a `PrivateAction` excluding the
auditor, carrying the action, detail and salt; an `Execute` choice that recomputes the hash and
checks it against the commitment; and a `Settlement` that consumes both, so the ledger enforces
that the completed action matches the original promise. `Preimage.daml` is pmjpawelec's and
michaelwhite's idea, built and measured on a real Canton sandbox. The credit is theirs; the
mistakes in it are ours.

---

Seven people, three months, one thread each. Every fix named above is in this repository today,
and every one of them was built after the post that prompted it, not before.
