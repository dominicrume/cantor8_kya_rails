# KYA Receipt Chain, version 1.4

A wire format for **tamper-evident receipts of agent actions, including the
actions that were refused.**

Status: draft by one author, with no independent implementation yet. "Stable" here means only that no seal has changed since 1.0. Reference implementations: [`kya_chain.py`](step-2-agent/kya_chain.py)
(Python, stdlib only) and [`verifier.html`](step-3-verify/verifier.html)
(browser, no dependencies). Conformance vectors: [`tests/vectors.json`](tests/vectors.json).

This document is written so that a third implementation — Go, Rust, TypeScript,
Java — can be produced from the text alone and proved correct against the
vectors. If the text and the reference implementation disagree, **the vectors
are the authority.**

---

## 1. Why refusals are in scope

Most systems log what succeeded. A log answers *what happened*. It cannot
answer *what was attempted and stopped*, which is the question asked after an
incident and the question asked by an auditor.

An agent that is refused has still acted. This format records the attempt, the
outcome, and **the rule that decided it**, with equal weight whether the answer
was yes or no.

## 2. The receipt

A receipt is a JSON object. These fields are REQUIRED:

| Field | Type | Meaning |
| --- | --- | --- |
| `n` | integer | 1-based position in the chain. MUST increase by exactly 1. |
| `what` | string | human-readable description of the attempt |
| `amount` | string | decimal as a **string**, never a JSON number — see §4 |
| `currency` | string | ASCII currency or instrument code, e.g. `CC`, `USD` |
| `instrument` | string | what was actually moved, or a statement that nothing was |
| `payee` | string | the counterparty the action was directed at |
| `rule` | string | the rule that allowed or refused it, in the decider's own words |
| `outcome` | string | what was decided. `ACCEPTED` / `REFUSED` for an action; other values are permitted — see §4a |
| `approved_by` | string | the authority the action was taken under |
| `ledger` | string | **which system decided.** See §6. |
| `at` | string | UTC timestamp, `YYYY-MM-DDTHH:MM:SSZ` |
| `prev` | string | the previous receipt's `seal`, or `GENESIS` for the first |
| `seal` | string | lowercase hex sha256 — see §3 |

Implementations MAY add fields. Any added field is part of the sealed body and
therefore changes the seal, so an implementation that adds fields is no longer
chain-compatible with one that does not. Add fields only when you control both
ends.

## 3. The seal

```
body  = the receipt object with the "seal" key removed
seal  = sha256_hex( canonical(body) + prev )
```

`+` is string concatenation. `prev` is the previous receipt's `seal`, or the
literal ASCII string `GENESIS` for the first receipt in a chain. `sha256_hex`
is lowercase hexadecimal, 64 characters.

The seal is computed over the body **and** the previous seal. Changing any
field of receipt *k* invalidates receipt *k* and every receipt after it.

## 4. Canonical form

`canonical(obj)` is JSON with:

- keys sorted by Unicode code point, ascending, at every level of nesting
- no whitespace: the item separator is `,` and the key separator is `:`
- non-ASCII characters escaped as `\uXXXX` (lowercase hex)
- no trailing newline

Within a string, these escapes are required — they are RFC 8259's, and they are
written out here because a third implementation was produced from this document
and had to infer them:

| character | escape |
| --- | --- |
| `"` | `\"` |
| `\` | `\\` |
| newline, carriage return, tab | `\n`, `\r`, `\t` |
| backspace, form feed | `\b`, `\f` |
| any other code point below `0x20` | `\u00XX`, lowercase hex |
| any code point above `0x7E` | `\uXXXX`, lowercase hex; above the BMP, a surrogate pair |

Forward slash is **not** escaped. Code point above `0x7E` is a rejection case in
practice — see section 5 — but the escape is specified so that implementations
agree on what they would have produced. `0x7F` (DEL) is permitted by section 5 and is
escaped as `\u007f` by this rule; Python, JavaScript and Go all do this, though no
conformance vector tests it yet.

In Python this is exactly:

```python
json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
```

JavaScript's `JSON.stringify` does **not** sort keys and does **not** escape
non-ASCII, so it MUST NOT be used directly. See §5.

### Why amounts are strings

`0.1 + 0.2` is not `0.3` in IEEE-754, and JSON number formatting differs
between languages: Python emits `1e-07`, JavaScript emits `1e-7`. A decimal
carried as a JSON number is not guaranteed to survive a round trip through two
languages with the same bytes. Carry it as a string and it always does.


### 4a. `outcome` is an open vocabulary, and a verifier MUST NOT reject one it does not know

`ACCEPTED` and `REFUSED` are the values for an action that was attempted. They
are not the only legal values, and this table used to imply they were.

A chain may open by stating the rules it was produced under — one entry,
`outcome` `POLICY`, carrying the cap and the allow-list as text — so that
"the agent did not overspend" can be checked against what "over" meant. The
same format carries audit findings, where an entry is `COVERED`,
`UNCOVERED` or `NOT TESTABLE`.

Therefore:

- A producer MAY use any ASCII `outcome`. It is sealed like every other field.
- A verifier MUST verify **seals**, not vocabulary. An unknown `outcome` is not
  a broken chain and MUST NOT be reported as one. Saying "tampered" about a
  record that is merely newer than your implementation is a false accusation,
  and §3's rule against that applies here too.
- A verifier MAY display an unknown `outcome` verbatim, and SHOULD NOT colour
  it as a failure. `POLICY` is neither a pass nor a failure; painting it red
  tells the reader something was refused when nothing was.

This is a clarification, not a format change: no seal computed under the old
wording differs under this one.

## 5. ASCII is mandatory in hashed fields

**Every string in the sealed body MUST be ASCII (code points 0–127).**

This is not stylistic. Python escapes non-ASCII to `\uXXXX`; JavaScript's
`JSON.stringify` emits the raw character. Same receipt, different bytes,
different hash. A chain containing one currency symbol verifies in Python and
fails in the browser:

```
PY: {"amount":"40.0","n":1,"what":"Pay supplier \u20a6500"}  -> 89e828df...
JS: {"amount":"40.0","n":1,"what":"Pay supplier ₦500"}        -> 71e44b13...
```

(Those are seals — `sha256(canonical + "GENESIS")` — not hashes of the line
above them. The two lines used to be printed identically, which made an
illustration of "different bytes" show the same bytes.)

A conforming implementation MUST refuse to seal a receipt containing a
non-ASCII character in any field, and MUST report which field. Failing at the
point of sealing is required: a chain that is already sealed and unverifiable
cannot be repaired.

Currency **codes** (`CC`, `NGN`, `GBP`) go in the receipt. Currency **symbols**
(`₵`, `₦`, `£`) are rendered at display time and never hashed.

## 6. The `ledger` field

`ledger` names the system that decided the outcome. A verifier displays it, and
because it is inside the seal it cannot be changed after the fact.

Where an outcome was produced by a simulation rather than the real system, the
value MUST say so. The reference implementation uses
`MOCKED (mirrors KyaMandate.daml; real rail = --devnet)` against a simulator
and `DevNet (real Canton, package 6d13f9948206)` against the live ledger.

A receipt that does not name its decider is not a receipt. It is a claim.

**`ledger` is the producer's own words, and a verifier MUST treat it as such.**
It is display text: sealed, therefore unchangeable after the fact, and entirely
unsubstantiated. A producer may write `Canton DevNet, an independent validator
refused this` into a chain that no ledger ever saw, and every seal will still
verify — because the seal covers the bytes, not the truth of them. What a
verifier is allowed to conclude from that string is governed by §6a, and the
answer is: nothing.

## 6a. Assurance level — derived, never declared

A chain that holds tells you nothing was edited. It does not tell you who
decided, and those are answered in the strongest word the format has —
"verified" — unless they are told apart. This section tells them apart.

**The level is computed by the verifier from what it has substantiated. It is
never read from a field.** That distinction is the whole mechanism: a level a
producer could write down is a level a producer could assert into being, and
the format would then record an over-claim instead of preventing it.

| Level | What the verifier has established |
| --- | --- |
| `self-attested` | The seals hold. Nothing about origin. The party who wrote this record is the party it is about. |
| `anchored` | The above, **and** the reader has independently confirmed the head seal and receipt count against an origin the producer does not control (§8). |
| `ledger-recorded` | Both of the above, **and** the reader has found every refusal in the chain recorded on that ledger, with the rule and the time the receipt claims. |

`ledger-recorded` exists because of an asymmetry the first two levels hide. An
accepted payment is corroborated by the thing it did: the money moved, and the
ledger says so. A refusal is corroborated by nothing, because the usual way to
enforce a rule is to abort the transaction, and an aborted transaction leaves
no trace. So in a chain of ten entries, the accepted ones are checkable against
the world and the refused ones are the producer writing about themselves —
which is exactly backwards, since the refusals are the half anybody asks for.

Closing it takes a change at the enforcement layer, not in this format: the
refusal has to be a transaction that SUCCEEDS and records what was refused,
instead of one that aborts. The reference implementation does this in
`KyaMandate.TryCharge`, which writes a `ChargeRefused` contract and moves no
money. A receipt for such a refusal MAY carry `ledger_ref`, the identifier of
that record.

`ledger_ref` is written by the producer and therefore establishes nothing by
itself. It is an address, not evidence. What it changes is that the producer's
claim is now falsifiable: the record is there with that rule at that time, or
it is not. Only the reader who went and looked may raise the level.

Rules:

- A verifier **MUST** report `self-attested` by default, including when
  `ledger`, `approved_by`, `instrument` or any other field says otherwise.
- A verifier **MUST NOT** report `anchored` on the strength of anything inside
  the document. The confirmation has to come from outside it, supplied by the
  reader.
- A verifier **MUST NOT** report `ledger-recorded` on the strength of
  `ledger_ref` being present, however many entries carry one. A verifier that
  cannot reach the ledger **SHOULD** say so beside the verdict and name the
  references it did not check, rather than let a passing seal check imply it
  did.
- A verifier **MUST NOT** report a level it did not establish, and **MUST NOT**
  offer a level the reader could mistake for one it did establish.
- A conforming verifier **SHOULD** show the level beside the verdict, because
  "holds" without it is the ambiguity this section exists to remove.

There is deliberately no `ledger-enforced` level, and `ledger-recorded` is not
a quiet version of one. It says a reader found these refusals written down on a
ledger. Whether the fence would have stopped the payment had the record not
been written is a fact about code, not about records, and no commitment scheme
reaches it — the same limit that stops a proof of solvency establishing that
the assets exist. A receipt records a decision; it does not make one.

The gap that remains at every level, stated so nobody sells past it: an attempt
that was never submitted leaves nothing behind either. `ledger-recorded` makes
a refusal that happened impossible to invent, delete, backdate or reorder. It
does not make a refusal that never reached the ledger appear.

## 6b. Disclosure: handing over part of a chain

A chain is all or nothing. Slicing entries out of it produces a file that
fails verification, because every seal covers the one before it. Handing over
the whole chain discloses everything in it, which for a regulated producer is
the reason they cannot hand it over at all.

A **disclosure** is a document carrying every entry's `n`, `outcome`, `prev`
and `seal`, and the full body of only some of them.

- `n`, `outcome`, `prev` and `seal` **MUST NOT** be withheld for any entry. If
  an entry could be hidden entirely, "here are my three refusals" would be
  indistinguishable from a chain that had thirty.
- A withheld entry **MUST** carry `"withheld": true` in place of its body, so
  that absence is a statement rather than a gap.
- A document **SHOULD** declare in `disclosing` the rule it applied. A
  verifier **MUST** check the document against its own declared rule: one
  claiming to show every refusal that also withholds one is refused.

A verifier establishes that positions run 1..n with every `prev` matching the
seal before it, that each shown body re-seals to the seal printed beside it,
and that each shown body's own `n` and `prev` agree with the entry that carries
it. That is INTERNAL CONSISTENCY. It is not proof that nothing was removed.

*Corrected 14 November 2026.* This paragraph said a verifier "establishes that
nothing was removed". It did not even establish internal consistency: a forger
could delete an entry, renumber the envelope and re-seal each shown body, and
the document passed, because a body's own `n` and `prev` were never compared to
the envelope's. They are now. A forger who ALSO rewrites every body's `n` and
`prev` and re-seals still produces a document that passes every check here,
because a seal is not a signature. Only a head held outside the document (6c)
can show that an entry was removed.

It does **not** establish a withheld entry's outcome. The body is absent, so
the label cannot be recomputed. The declared rule is what makes it checkable
in the ordinary case, and nothing else does.

**Withholding a body does not withhold its contents.** A refusal reading
`would exceed the cap: 10.00 + 999.00 > 100.00` states the running total, and
the 10.00 is an accepted payment withheld two entries above. This cannot be
redacted, because editing a shown body breaks its seal. A producer SHOULD be
shown what a disclosure gives away before sending it.

## 6c. Non-equivocation: proving nobody changed the set afterwards

6b shows a disclosure is internally consistent, so a clumsy removal is visible.
It does not prove nothing was removed, and it does not prove nothing was
hidden inside one.

A withheld entry still declares its `outcome`, but its body is gone, so
nothing can contradict the declaration. The `disclosing` rule in 6b catches a
withheld entry that admits it was refused. It cannot catch one relabelled
`ACCEPTED`. That is the only question an auditor asks about a population of
exceptions: an auditor does not want the exceptions, it wants to know the
exceptions are all of them.

A hash chain answers sequence integrity. It does not answer this, because
the seal of a withheld entry covers a body the reader never sees.

A disclosure **MAY** carry an `outcomes` field: a digest over every entry's
position and outcome, with the same shape as a seal.

```
digest[0] = "GENESIS"
digest[i] = sha256( canonical({"n": n_i, "outcome": outcome_i}) + digest[i-1] )
outcomes  = digest[last]
```

`n_i` is the entry's own `n` when that is an integer, and otherwise its
1-based position. `outcome_i` is the empty string when the field is absent or
null, and `str(outcome)` otherwise. Those two rules exist because an absent
field is the first place two implementations drift.

- A producer **SHOULD** compute `outcomes` over the **full** chain as it is
  written, not at disclosure time.
- A verifier that finds `outcomes` **MUST** recompute it from the entry-level
  outcomes it can see and refuse the document if they differ.
- A verifier that finds no `outcomes` **MUST NOT** treat its absence as a
  failure, and **MUST NOT** treat its absence as a claim. Disclosures written
  before 6c make no such claim.

### What this is worth, exactly

**Alone, it proves nothing.** The producer writes the document and could
recompute the digest over the same lie. This is stated here, in the
specification, because it is the easiest property in this format to
overclaim.

Its value is that it makes NON-EQUIVOCATION **anchorable**. Before 6c there was
one value worth pinning to an origin the producer does not control, the chain
head, and pinning it proved the chain had not been swapped. It said nothing
about the outcome labels on withheld entries. One anchored value now covers
both, at the cost of one hash per receipt.

### The hole this does NOT close, named plainly

**Write-time omission.** Everything above is about what happens to the set
after it exists. A producer who simply never writes a receipt for a refused
attempt produces a chain that is internally perfect, a digest that verifies,
and an anchor that every witness will cosign forever. There is no gap to
find, because the entry was never there.

So `outcomes` proves that the set was not edited, reordered or relabelled
after it was anchored. It does not prove the set is all of them. Those are
different claims and this section used to run them together under the word
*completeness*, which was wrong and is corrected here.

The only thing that closes write-time omission is an independent writer: a
second party who must co-sign before the action proceeds, so that omitting
the record and performing the action are the same transaction. On Canton
that means an auditor as a co-signatory on the mandate, not an observer.
That is a design this format does not yet have and a ledger connection this
project does not yet have, and neither fact is improved by calling the
digest something it is not. Section 8 says the same thing and means it.

So: anchor `head` and `outcomes` together, or `outcomes` is decoration.

## 6d. `topology`: pinning an independence claim to a snapshot

A disclosure may assert that authority was split between parties who are
independently operated. The ledger cannot support that claim. It records
which **parties** are named, and `PartyToParticipant` records which
participants were **eligible** to confirm, but Canton separates cryptographic
identities from real-world ownership: distinct node identifiers are not
distinct operators, and which nodes actually supplied approvals for a
particular transaction is not recoverable at all.

Georgi Radev of LimeChain established that on forum.canton.network topic
9323 on 2026-11-04, and the claim was split in two in public on 2026-11-09 as
a result. What a reader can check is who was named. Who ran their node stays
an off-ledger assertion.

tonozzibeverley953 proposed the remedy on the same topic on 2026-11-13:

> "if independence stays an off-ledger assertion, tie it to a specific
> topology snapshot by recording that export's hash, time and validity
> interval in the audit package. It still won't prove who controlled the
> nodes, but it stops the claim from floating free of the configuration it
> describes and makes later threshold or hosting changes visible."

So a disclosure **MAY** carry a `topology` object. It has exactly four
fields, all strings, all required when the object is present:

| field | meaning |
|---|---|
| `digest` | `sha256:` followed by 64 lowercase hex characters, over the topology export exactly as it was read |
| `exportedAt` | when the export was taken, RFC 3339 with a `Z` offset |
| `validFrom` | start of the validity interval the export itself states |
| `validTo` | end of that interval, or the string `OPEN` if it had none |

A verifier **MUST** check the shape and **MUST NOT** claim more than the
shape. It does not hold the export, so it cannot confirm the digest, and it
could not confirm independence even if it did.

What this is worth, stated exactly, because the proposer stated it first and
more modestly than a seller would: it does not prove who controlled the
nodes. It pins the assertion to one named configuration at one named time, so
a later hosting or threshold change becomes visible to anyone who compares
two disclosures. It converts a claim nobody can check into one somebody can
falsify, which is a smaller thing and the only honest one available.

A disclosure that carries no `topology` is not worse formed. It is making a
smaller claim, and a reader should read it as one.

## 6e. `agent_ref`: pointing at an identity without asserting one

A receipt MAY carry `agent_ref`, an opaque string naming the identity the agent
acted under: a DID, an Agent Passport identifier, an OAuth client id, an ERC-8004
registry entry, or any other address a reader can resolve. It exists so that an
identity system can point at a chain without this format competing with it, and so
a receipt can point back.

`agent_ref` is written by the producer and therefore establishes nothing by itself.
It is an address, not evidence. It does not say the agent really is who the string
names, and no identity system has been asked.

Rules:

- `agent_ref` is present only on receipts that have one. An empty value on every
  receipt would change the canonical form of every chain ever sealed (§4). A verifier
  canonicalises the keys it finds, as it already must for `ledger_ref`.
- It MUST be ASCII (§5) and SHOULD NOT exceed 256 characters. A producer MUST refuse a
  longer value rather than truncate it, because a truncated reference points nowhere.
- A producer SHOULD begin it with a scheme, such as `did:`, `aap:`, `oauth-client:`,
  `erc8004:` or `mcp-client:`, so a reader knows what to resolve. `mcp-client:` means
  the client software name and version sent in an MCP request's `_meta`
  (`io.modelcontextprotocol/clientInfo`). That is a label the caller chose, not an
  authenticated identity.
- A producer that points at a KYA-OS delegation credential (the Decentralized Identity
  Foundation's agent identity and delegation format) SHOULD use the scheme
  `kya-os-delegation:` followed by `sha256:` and exactly 64 lowercase hexadecimal digits,
  for example `kya-os-delegation:sha256:` plus the digest, 89 characters in all. That is a
  pointer, not the credential: the receipt does not carry the credential, a reader must
  obtain it from the issuer or the agent, and holding only the pointer a stranger can confirm
  that a credential they were handed matches it, and nothing about whether it was valid when
  the receipt was sealed. The scheme name is this format's own convention. KYA-OS does not
  define it, and a verifier **MUST NOT** read it as KYA-OS having been consulted.
- A verifier **MUST NOT** report any level above `self-attested` on the strength of
  `agent_ref` being present, however many entries carry one, and **MUST NOT** treat
  it as having resolved or checked it. A verifier that does resolve it SHOULD say what
  it checked and with what, beside the verdict, and the level is still raised only by
  the reader who went and looked (§6a).

Vector 21 makes the field binding: it appears only on receipts that have one, so an
implementation with a fixed field list seals it differently.

## 6f. Pins: telling the same chain from a fresh valid one

A chain that verifies proves nothing inside it was edited. It does not prove it is the
chain that existed yesterday, because deleting the file and starting again produces a
chain that verifies just as well. Found by an engineer reading the 1.3.1 fix on
23 November 2026, and open until now.

A **pin** is `{"n": <receipt count>, "seal": <the final seal>}`, with `{"n": 0, "seal":
"GENESIS"}` for an empty chain. A **pin log** is a file of pins, one JSON object per
line, that the producer only ever appends to and keeps outside the directory the chain
lives in.

A verifier given a pin log:

- MUST first verify the chain (§3), and fail if it does not hold;
- MUST fail if any pin is malformed, rather than skip it;
- MUST fail if the chain has fewer than `n` receipts (truncated, or deleted and restarted);
- MUST fail if receipt number `n` does not carry exactly the pinned `seal` (history was
  replaced by another valid chain);
- passes a chain that extends a pinned one, because every earlier pin is still true.

A producer given a pin log MUST check the chain against it BEFORE appending, and refuse
to write if it fails, and SHOULD append a pin after every write.

What a pin does NOT do:

- It does not say who changed the chain, or why, only that it is no longer the pinned one.
- It cannot rebuild lost history. It proves sameness.
- A pin log on the same disk as the chain, writable by the same party, is only as safe
  as that disk: whoever can delete the chain can delete the pins. It becomes evidence
  against that party only when it is kept somewhere they cannot write.
- It MUST NOT raise the assurance level (§6a). A pin the producer wrote is the
  producer's own record. `anchored` still needs the reader to have confirmed the head
  against an origin the producer does not control (§8).
- It is implemented in the Python package only. There is no conformance vector for it
  yet, and so nothing here shows that a second implementation agrees.

## 6g. Witness: a pin the writer cannot forge or quietly delete

A pin kept where the producer can write (§6f) is the producer's own record. A **witness**
is a separate process, run as another user or on another machine, that holds a key the
producer never has.

A witness:

- accepts a pin `{"n", "seal"}`, and records `{"n", "seal", "t", "mac"}` in an append-only
  log, where `t` is the witness's own clock in whole seconds and
  `mac = HMAC-SHA256(key, "knowyouragenticai-witness-1\n" + canonical({"n","seal","t"}))`;
- answers a pin it has already recorded with the same entry, and answers a DIFFERENT seal
  at a count it has already recorded with a refusal (HTTP 409), which is what stops a
  chain regenerated from nothing from being accepted as the same chain;
- refuses to record, and refuses to answer, if any line of its own log fails its MAC.

A producer given a witness MUST fetch the witness's pins and check the chain against them
BEFORE appending (the §6f rules), MUST refuse to write if the witness cannot be reached,
and SHOULD send the new head after every write. If the witness does not record it, the
producer MUST say the receipt was saved and NOT witnessed.

A verifier that holds the key MUST check every witnessed pin's MAC before it trusts the
pin, then apply the §6f rules. A verifier without the key can compare the pins but MUST say
that the MACs were not checked.

What a witness does NOT do:

- It is not a transparency log. The MAC is symmetric, so anyone able to check it can also
  forge it, and nobody outside the key holders has more than the witness operator's word.
  Publishing heads to a log the operator does not control is not built.
- It protects nothing if the producer can read the key, write the witness's log, or choose
  the witness. The witness address is operator configuration and MUST NOT be a tool argument:
  an agent that can name the URL can aim the server at any host. A witness the agent
  supplies proves nothing to a reader who did not choose it; the verifier must use a witness
  and key it chose.
- The standard library has no asymmetric signing, so a key the producer cannot touch means a
  separate process or user, not an HSM.
- It does not say who changed the chain. It MUST NOT raise the assurance level (§6a).
- It is Python only, exercised on localhost only, with no conformance vector.

## 6h. The cap check: replaying the accepted entries against the sealed policy

A chain that verifies (section 7) proves nothing in it was edited. It does not add up the
amounts, so a chain whose operator accepted 60 and then 60 under a sealed cap of 100 verifies.
This section says how a stranger holding only the receipts finds that out. It is an OPTIONAL
profile: an implementation that does not provide it still conforms to sections 1 to 7. It is
versioned by its own vectors, [`tests/cap_vectors.json`](tests/cap_vectors.json) (profile
`cap-1`), and changes no seal. Where this text and a vector disagree, the vector wins.

**What it proves, and what it does not.** It proves the LOG is consistent with the policy the
operator sealed as entry one. It does not prove money moved or did not move: a ledger enforces,
this reads a record. An operator who writes a false record under a true cap is not caught here.

**The answer** is one of three states, and a check that cannot be made MUST NOT read as one that
passed:

- `WITHIN THE CAP`: every ACCEPTED entry fits the policy.
- `VIOLATION`: the first entry that does not, named by its 1-based place in the chain (not by
  its `n` field).
- `CANNOT CHECK`: anything else, listed below.

**The procedure.**

1. If the chain does not verify (section 7), the answer is `CANNOT CHECK`.
2. Entry 1 MUST have `outcome` `POLICY` and a string `rule`, and every character of that
   string MUST be ASCII; otherwise `CANNOT CHECK`.
3. Read the policy from `rule`. Everything from the first `; note=` to the end is a note and is
   never read as a rule. The rest is split on `; `. The first part MUST be
   `cap=` AMOUNT ` ` CURRENCY, where AMOUNT matches `[0-9]+(\.[0-9]+)?` and CURRENCY is one or
   more characters other than a space. The second MUST be `allow=[` then the payees separated
   by `,` then `]`. Every later part MUST be `period=` one to nine digits `s`, or `expires=`
   followed by text, and each of those at most once. Anything else is unreadable, and an
   unreadable policy is `CANNOT CHECK`. An empty `expires=` means none; `period=0s` means none.
4. A number (an AMOUNT, or an entry's `amount`) is at most 64 characters and matches
   `-?[0-9]+(\.[0-9]+)?`, digits being `0` to `9` only. No exponent, no sign other than a
   leading `-`, no space, no separator. Arithmetic on numbers is exact decimal arithmetic.
5. A time is exactly `YYYY-MM-DDTHH:MM:SSZ` with every field two digits (four for the year),
   a real calendar date and time (seconds 00 to 59), and a year of 1970 or later. Anything
   else is unreadable.
6. Replay entries 2 onward in order, with `spent` starting at 0 and the window start at the
   time of entry 1. If the policy has a period and entry 1's time is unreadable, `CANNOT
   CHECK`. For each entry:
   1. If the policy has a period or an `expires`, and this entry's `at` is unreadable, `CANNOT
      CHECK`.
   2. If `outcome` is not `ACCEPTED` or `REFUSED`, `CANNOT CHECK`. (Including a second `POLICY`:
      a policy declared halfway cannot raise a cap.)
   3. If the policy has a period and `at - window start >= period` (in seconds), the budget
      starts again: window start becomes `at`, `spent` becomes 0. This happens for every entry,
      REFUSED included, as the live policy does.
   4. A `REFUSED` entry changes nothing else.
   5. An `ACCEPTED` entry is a `VIOLATION` at the first of these that holds, in this order:
      its `amount` is not a string or not a number; its `currency` is not the policy's; its
      amount is not greater than zero; its `payee` is not a string, or is not one of the
      policy's payees; the policy has an `expires`, this entry has a time, and the entry's time
      written as `YYYY-MM-DDTHH:MM:SSZ` is greater than or equal to `expires` as a string
      compared byte by byte; `spent` plus the amount is greater than the cap.
   6. Otherwise add the amount to `spent`.
7. If every entry passes, the answer is `WITHIN THE CAP`.

**Limits.** A payee containing a comma, or the text `; note=`, cannot be told from the policy's
own separators. Times have one-second resolution, so a rolling window can differ from the live
one by up to a second, in the agent's favour. A live policy given a value this grammar refuses
(an exponent, a number over 64 characters) reads as `CANNOT CHECK` or `VIOLATION` here, which is
the safe direction.

## 6i. Door classification: gating a one-way action on a real decision

A `two_way` door is reversible: an analyst can catch a mistake on review. A `one_way`
door is not (closing an alert, moving money, disabling an account), and the point of
telling them apart is to gate the one-way kind on a decision that was actually sealed,
rather than trusting the agent's own word that it checked.

A receipt MAY carry `door_type`, one of `VALID_DOOR_TYPES` (`two_way` or `one_way`).
Only a `one_way` receipt carries `approval_status` or `approval_ref`; a `two_way`
receipt carries neither.

For `door_type="one_way"`, a producer MUST write exactly one of these two shapes,
written under `approved_by` like every receipt. Anything else MUST raise
`ApprovalRequired` and seal nothing:

- **An APPROVAL receipt.** `approval_status` is one of `VALID_APPROVAL_STATUSES`
  (`pending`, `approved`, `rejected`), and `approval_ref` is absent.
- **An ACTION receipt.** `approval_ref` is the 1-based `n` of an earlier receipt in
  the same chain, and that earlier receipt MUST itself have `door_type="one_way"`
  and `approval_status="approved"`. `approval_status` is absent. A rejected or
  pending decision, a reference to the wrong kind of receipt, or a reference to
  nothing, all raise `ApprovalRequired`.

There is no `auto_approved`: a one-way door is never approved by default, so that
value is rejected outright rather than given a meaning that would let a one-way
action skip the gate.

Rules:

- `door_type`, `approval_status` and `approval_ref` are present only on receipts
  that have one, for the same canonical-form reason as `agent_ref` (§6e): a chain
  that never classifies a door seals byte-for-byte as before.
- Like `ledger_ref` (§6a), this is self-attested: it proves a decision was sealed
  into the chain before the action was, not that the decision was the right one.
- A verifier MAY independently re-derive this rule from the receipts' own content
  rather than trusting the producer's gate at write time, so that a hand-forged but
  internally consistent chain still fails on a one-way receipt that is not an
  approval and does not point at one that was approved.
- It is Python only, with no conformance vector yet, the same position Pins (§6f)
  and Witness (§6g) started from.

## 7. Verification

```
prev = "GENESIS"
for each receipt r in order:
    if r.prev != prev:                       FAIL at r.n
    body = r without "seal"
    if sha256_hex(canonical(body) + prev) != r.seal:   FAIL at r.n
    prev = r.seal
PASS
```

A verifier MUST report the position of the **first** failing receipt. Every
receipt at or after that position is unverifiable, and a verifier SHOULD show
them as such — a tamper at position 2 of 6 breaks five receipts, not one.

Verification requires no network, no key material, and no trust in the
producer. This is the point: the reader recomputes rather than believing.

## 8. What this format does not do

Stated plainly, because a security format that overstates itself is worse than
none:

- **It is not signed.** It proves internal consistency, not origin. Anyone can
  produce a valid chain saying anything, and a forged one verifies green in
  every implementation here — that is a property of the format, not a bug in
  the verifiers.

  The reference application now binds it the way this paragraph has always
  recommended: the principal publishes the final seal and the receipt count as
  a `ChainAnchor` contract on Canton (`step-1-mandate/daml/KyaAnchor.daml`,
  `tests/devnet_anchor.py`). Forging a chain then also means forging a contract
  signed by a party whose key you do not have. **The count is published
  alongside the seal on purpose**: a chain truncated after receipt 3 still
  verifies, and its head is a real seal — the count is what catches it.

  This is a binding, not a signature: the format is unchanged, every seal is
  unchanged, and every conformance vector that existed then still holds. An unanchored chain is
  still a valid chain; it just carries no claim about where it came from.
- **It does not prove the rule was enforced.** `rule` is a string. The
  guarantee that a limit was actually applied comes from wherever the decision
  was made — in the reference application, assertions in a Daml choice body.
  This format records the decision; it does not make it.
- **It does not prevent deletion of the whole chain.** It makes *editing*
  detectable, not *discarding*. Publish the final seal somewhere you do not
  control if that matters.

## 9. Conformance

An implementation conforms if it reproduces every seal in
[`tests/vectors.json`](tests/vectors.json) and reaches the stated verdict on
each chain, including the failure positions and the ASCII rejections.

```bash
python3 tests/conformance.py      # reference, Python
node    tests/conformance.js      # reference, JavaScript
```

An implementation that provides the optional cap check (section 6h) also reproduces every verdict in
[`tests/cap_vectors.json`](tests/cap_vectors.json). That file is separate on purpose: it adds no
case kind to `vectors.json`, so an implementation without section 6h is unaffected.

```bash
python3 tests/cap_conformance.py  # reference, Python
node    tests/cap_conformance.js  # JavaScript
cd impl/go && go test ./...       # Go
```

Adding an implementation in another language is the most useful contribution
you can make to this spec. See [CONTRIBUTING.md](CONTRIBUTING.md).

---

Version **1.4**. Changes that alter any seal require a new MAJOR version; none of 1.1, 1.2, 1.3 or 1.4 alters one.

1.0 -> 1.1 added §4a, which states that `outcome` is an open vocabulary and that a verifier must check seals rather than vocabulary. Every 1.0 seal is unchanged and every 1.0 chain still verifies, so this is a minor version: it tells a 1.0 implementer that they may see values they do not recognise, and that rejecting one would be a false accusation rather than a finding.


1.3 -> 1.4 added §6e, the optional `agent_ref` field a receipt may carry to point at the identity an agent acted under (a DID, an Agent Passport id, an OAuth client id). It exists because the MCP specification moved to a stateless protocol in which every request carries the caller in `_meta`, and identity standards are converging elsewhere: the format's part is to carry an address and refuse to treat it as evidence, the same position it takes on `ledger_ref`. Vector 21 makes the field binding. Every 1.0 to 1.3 seal is unchanged, and a chain with no `agent_ref` is byte-identical to what 1.3 produced. There are now 21 conformance vectors, and the 20 that existed before it are unchanged.

1.2 -> 1.3 added the `ledger-recorded` level to §6a, and the optional `ledger_ref` field a receipt may carry to name the ledger record of a refusal. This exists because of a hole the first two levels hid: an accepted payment is corroborated by the money moving, and a refusal enforced by an aborting assertion is corroborated by nothing, so the half of the chain anyone actually asks for was the half backed only by the producer's word. Closing it is a change at the enforcement layer, not in this format, and the format's part is to carry an address and refuse to treat it as evidence. Vector 20 makes the field binding: it appears only on receipts that have one, so an implementation with a fixed field list seals it differently. Every 1.0, 1.1 and 1.2 seal is unchanged, and a chain with no ledger references is byte-identical to what 1.2 produced.

1.1 -> 1.2 added §6a: the assurance level is derived by the verifier from what it substantiated, never read from a field, and there is deliberately no `ledger-enforced` level. Vector 18 makes it binding -- a receipt whose every field claims an independent decider, sealed correctly, that must still verify as `self-attested`. Every 1.0 and 1.1 seal is unchanged.

---

## 10. Related work

Read on 23 November 2026. All are individual drafts or community-group work, not ratified
standards, and none has an implementation this author has run. This format does not claim to
be the first to record a refusal in a hash-chained or signed receipt.

- `draft-noa-scitt-ai-agent-receipt`: SCITT profile with hash-chained action receipts and a
  BLOCKED verdict.
- `draft-kamimura-scitt-refusal-events`: ATTEMPT and DENY claim sets over SCITT, refusal as
  its sole subject, which states that it knows of no external implementations.
- `draft-gruszka-audit-decision-receipts`: signed DENY receipts with no chain.
- `draft-gilda-audit-agent-audit-record`: an in-toto predicate in a DSSE envelope.
- `draft-aip-agent-identity-protocol`: an identity protocol whose proxy writes a record per
  outcome, denials included.
- DIF KYA-OS (Know Your Agent Operating System): an identity framework with a similar
  acronym. It is a different thing.

What this format adds is narrow: the assurance level is derived by the verifier and never
read from a field (6a), a refusal can be bound to the transaction that enforces it (the Daml
reference, outside this wire format), and the conformance vectors with a stdlib verifier. It
is unsigned, so a forged chain verifies (section 8); the drafts that use signatures cover
that and this format does not.

## Implementing this in production

The format is free to implement and always will be. What the format cannot tell
you is whether your agent should have been allowed to try in the first place,
which decisions it may take alone, or who answers for the ones it gets wrong.

That assessment is the assurance engagement:
**[rumedominic.com/assurance](https://rumedominic.com/assurance)**
