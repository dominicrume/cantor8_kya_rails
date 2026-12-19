# Changelog

`knowyouragenticai-receipts`. Dates are the day the work landed on `main`, not
the day it was released — a version with no release date below has not been
published.

The format follows [Keep a Changelog](https://keepachangelog.com/); the version
numbers follow [semver](https://semver.org/), which here means a **major** bump
is reserved for a change that breaks a chain somebody already has. Receipts are
meant to outlive the code that wrote them, so that bar is high.

---

## [1.6.0] — 2026-12-03

### Added

- **`ContentGate`.** `Policy` and `guard` enforce a spending rule before the spend happens,
  sealed either way. `ContentGate` is the same shape generalised to any content rule: a
  function decides `(allowed, why)` over arbitrary content and context, the decision is
  sealed into the chain, and `release()` returns the content only on ACCEPTED, raising the
  same `Refused` `guard.py` already raises otherwise. Built by turning a real one-off demo
  (an independent researcher's finding that a production AI product cited true facts and
  never denied an ancestry claim the facts did not support) into a documented primitive:
  the demo (`identity_gate_demo.py`) now runs on `ContentGate` itself, with its own domain
  rule, instead of a hand-rolled gate function nothing else could reuse.
- `kya mcp` and the standalone `knowyouragenticai_receipts` MCP server now write one line to
  stderr on startup, pointing at a place to say you're running this for real:
  https://github.com/dominicrume/cantor8_kya_rails/discussions/1. Neither package phones
  home; the download count on PyPI was the only existing signal, and it is anonymous and
  aggregate. Set `KYA_NO_BANNER=1` to silence it. Stdout, the JSON-RPC stream, is untouched.

## [1.5.0] — 2026-11-29

### Added

- **Sealed `audit` field (`Chain.stamp(..., audit=<mapping>)`).** An optional mapping sealed into the
  receipt alongside every other field, so a receipt for work an agent PRODUCED can carry the measured
  quality of that work: a code-quality reading, the tool and version that produced it, and a SHA-256 of
  the full report. Altering the recorded quality breaks the chain exactly as altering the amount would.
  Present only when supplied, exactly like `ledger_ref` and `agent_ref`, so every chain already written
  seals byte-for-byte as before and all 20 conformance vectors are unchanged. Other-language
  implementations already canonicalise unknown keys, so a chain with `audit` verifies cross-language
  with no new rule. Self-attested like every field: it records what a reader can re-run against the
  named hash, not a guarantee the reading is favourable. This is what lets the combined `kya` product
  seal the code auditor's reading into the receipt in one step (`code_scan_and_stamp`).

## [1.4.0] — 2026-11-23, published 2026-11-26

### Added

- **Witness (SPEC 6g).** A pin kept on the chain's own disk is only as safe as that disk. A witness
  is a separate process, run as another user or on another machine, that records each pin with its
  own clock and a MAC (a keyed hash) from a key the agent never holds, and refuses a second,
  different seal at a count it has already recorded. The witness is OPERATOR
  configuration, never a tool argument: set `KYA_WITNESS_URL` (and, for the verifier,
  `KYA_WITNESS_KEY_FILE`) in the server's environment. An agent that could name the URL could
  make the server contact any host. With it set, `kya_stamp` asks the witness BEFORE writing,
  fails closed if it cannot be reached, and reports a write the witness did not record as NOT
  witnessed; `kya_verify` reports `witness_check`, saying whether the MACs were checked. A
  redirect from the witness is refused, and a refusal reports only a status, never the reply body. Run one with
  `python3 -m knowyouragenticai_receipts.witness serve`. The MAC is symmetric, so this is not a
  transparency log such as Sigstore Rekor: only a holder of the key can check it, and nobody
  outside has more than the witness operator's word. Python only, no conformance vector,
  tested on localhost only. `tests/witness_smoke.py`.

- **Pins (SPEC 6f).** A hash chain cannot tell a chain from a fresh valid one: delete the file,
  start again, and it verifies. `head_pin()` and `check_pins()` now give the count and final seal
  to keep elsewhere, and catch truncation, delete-and-restart and replacement with another valid
  chain. `kya_stamp` takes an optional `pin_file` (an append-only log), refuses to extend a chain
  that no longer matches it, and appends a pin after each write; `kya_verify` takes the same
  and reports `pin_check`. A pin never raises the assurance level, and one kept on the same disk
  is only as safe as that disk. Python only, no conformance vector yet. `tests/pin_smoke.py`.
- **`agent_ref` (SPEC 6e, spec 1.4).** A receipt may now carry `agent_ref`, a pointer at the
  identity an agent acted under: a DID, an Agent Passport id, an OAuth client id. It is optional,
  present only when set, at most 256 ASCII characters, and **establishes nothing**: it is an
  address, not evidence, and a verifier must still report `self-attested`. It exists so identity
  systems can point at a chain without this format competing with them. Conformance vector 21
  makes it binding; Python, JavaScript and Go agree, 21 of 21. No existing seal changed, and a
  chain with no `agent_ref` is byte-identical to 1.3.
- **MCP server speaks the stateless protocol (2026-07-28), alongside the old handshake.** Requests carry the caller in `_meta`, `server/discover` is implemented, a request missing a required `_meta` field is `-32602`, an unsupported version is `-32022` with the list that is supported, and nothing is remembered from one request to the next. A non-object request gets `-32600` instead of crashing the server.
- **`kya_stamp` takes `agent_ref`,** defaulting to `mcp-client:name/version` from the request's `_meta` when omitted, labelled as a client label and not an identity.


### Fixed (MCP server hardening, found by an adversarial suite on 26 November 2026)

Found by `tests/mcp_adversarial_smoke.py` (81 tests, 66 pass, 8 fail, 7 skipped here) and
`tests/mcp_failclosed_smoke.py`. The 8 that still fail are all path confinement and are NOT
fixed: `save_path`, `pin_file` and `file_path` still accept `../`, absolute paths and symlinks.
Not "secure": these are the attacks that were tried.

- **No input ends or hangs the server.** Invalid UTF-8, JSON nested 10,000 deep, a 5,000 digit id,
  an integer where a path goes (it was treated as a file descriptor and closed stdout), a FIFO or
  `/dev/zero` as a path, and NaN or Infinity ids no longer kill it. Caps: nesting 64, request
  line 16 MiB, string field 64 KiB, input file 64 MB, id 256 characters.
- **Reads fail closed.** `kya_status` reports `verified:false` for a file that does not parse
  (it said `true`). `kya_disclose` refuses a missing, empty or tampered chain, and refuses a
  `save_path` that is the chain or a pin log (it could replace the evidence). `kya_verify` no
  longer falls back to an empty chain. Duplicate keys in a request are refused.
- **One chain per file, with a lock, committed after the write.** Stamping `a.json` then `b.json`
  no longer puts `a.json`'s receipts in `b.json`. A failed save no longer leaves the receipt
  counted. In a 20-process test, stamps were lost before; none are now.
  A `<chain>.lock` file now sits beside each chain; temp files have unpredictable names.
- **Behaviour you will notice:** an unknown tool is now `-32602` (was `-32601`); bad arguments
  are `isError` results, never `-32000`; a request id over 256 characters is `-32600`.

## [1.3.1] — 2026-11-21

### Fixed (VeritaPort Independent Review Hardening)

- **Fail-Closed on Tampered Files (`kya_stamp`):** Attempting to stamp onto an existing receipt file that fails verification now aborts immediately with an error and **never overwrites** the file. Preserves tamper evidence on disk instead of replacing the history with a 1-receipt chain.
- **Atomic File Writing:** All disk writes in `handle_stamp` and `handle_disclose` now write to a temporary file (`.tmp.<pid>`) and atomically replace the destination via `os.replace()`, preventing partial or corrupted files.
- **Default Persistence Path:** `kya_stamp` now defaults `save_path` to `receipts.json` in the current working directory if omitted, preventing silent in-memory loss across server restarts.
- **Accurate Verification Claims (`kya_verify`):** Tool description and response message updated to explicitly state that standalone verification proves no entries were edited, and that proving no tail truncation or rebuilt histories requires comparing against an external anchor.
- **Safe Overwrite Protection (`kya_disclose`):** Refuses to overwrite an existing file unless `overwrite=True` is explicitly passed.
- **Explicit Currency/Unit Requirement:** Removed silent `"USD"` fallback in `kya_stamp`. `currency` is now required and accepts non-financial units (e.g., `QUERY`, `EVENT`, `ANSWER`).

---

## [1.3.0] — 2026-11-21

### Added

- **Native Model Context Protocol (MCP) Server.** Built-in standard library
  JSON-RPC 2.0 server over stdio for AI assistants (Claude Desktop, Claude Code,
  Cursor). Zero external dependencies.
  Exposes tools:
  - `kya_stamp`: Append an action/refusal attempt to the receipt chain, sealing onto the previous SHA-256 seal.
  - `kya_verify`: Verify receipt chain integrity from a file or JSON array.
  - `kya_disclose`: Generate selective disclosure for audits (revealing refusals while withholding accepted transactions).
  - `kya_status`: Inspect the current session chain status and head hash.
- **CLI MCP Launcher.** Run directly via `python -m knowyouragenticai_receipts mcp`
  or via the new console script `kya-receipts-mcp`.

---

## [1.2.0] — 2026-10-22

### Added

- **`disclose` — hand over the refusals without handing over the book.** A
  stablecoin issuer can give a counterparty every refusal a control produced
  and none of the payments that went through. `disclose(chain)`,
  `refusals_only(chain)` and `check_disclosure(doc)`, with
  `what_this_reveals(doc)` stating in plain words what a reader learns and
  what they do not. Disclosure spec **1.3**.
- **`outcome_digest` — SPEC 6c, non-equivocation.** Each entry's position and
  outcome gets its own digest, same shape as a seal:
  `digest[i] = sha256(canonical({"n": n, "outcome": outcome}) + digest[i-1])`.
  Withhold a refusal, relabel it accepted, and the digest stops matching.
- **`assurance` — derived by the verifier, never read from a field.**
  `SELF_ATTESTED`, `ANCHORED`, `LEDGER_RECORDED`. A producer cannot write its
  own assurance level into a document and have a reader believe it.

### What this version does NOT claim

Named here because the opposite was claimed for four hours on 10 October,
before the heading was corrected.

**`outcome_digest` is not completeness.** It proves non-equivocation and
append-only ordering. A producer who never writes an entry computes the
digest over the shorter list and it verifies perfectly. Write-time omission
is unreachable by any commitment scheme, because the producer chooses what to
commit to.

arXiv:2609.32495 ("Hearsay", 26 September 2026) demonstrates this
independently: 28 omissions injected into deployed agent harnesses, caught in
full by an append-only log kept **outside** the harness, and **caught not at
all by a hash chain over the harness's own record**. That is this package with
no anchor, described exactly. The digest is worth having only once it is
pinned somewhere the producer does not control.

The ledger half of that answer lives in `step-0-refusal` in the repository and
is Daml, not Python. It does not ship in this package and never has.

### Fixed

- **`py.typed` promised types that `mypy --strict` would not accept.** The
  marker said the annotations were a contract; the annotations did not hold up
  under strict checking. Now they do, and CI checks it, so the promise is
  enforced rather than asserted.

### Unchanged on purpose

The canonical form and the seal. `canonical()` is still sorted keys with
`","` and `":"` separators, ASCII-escaped, and
`seal = sha256(canonical(body) + prev)`. **Receipts written by 1.0.0 verify
under 1.2.0 and always will.** A change here would be a major version,
because receipts are meant to outlive the code that wrote them.

---

## [1.1.0] — 2026-09-10

### Added

- **`Policy` — the rules an agent ran under, sealed into the chain that records
  them.** `Policy(cap=..., currency=..., allow=[...])` and `policy.open()` make
  the policy the first receipt, carrying the cap, allow-list, period and expiry
  as readable text. Every later entry hashes it through `prev`.
- **`guard` and `attempt` — enforcement, not annotation.** A decorator around
  any callable: the policy is checked, the receipt is written, and only then is
  the function called. On a refusal it raises `Refused` and the wrapped function
  **does not run**.
- **`Refused`**, carrying the rule that caused it, so a caller can show the real
  reason rather than inventing one.
- **`Chain.save(path)` and `Chain.load(path)`.** `save` verifies before writing,
  so a file this library wrote is never one it would refuse to read back;
  `load` verifies before returning, so a tampered chain cannot be extended with
  every later receipt sealed onto a lie.
- **Conformance vector 17, `unknown-outcome-is-not-tampering`** — an entry whose
  `outcome` is not `ACCEPTED` or `REFUSED`, so the rule below is enforced rather
  than asserted. Python, JavaScript and Go all pass 17/17.

### Fixed

- **The central claim was not true.** A receipt reading `REFUSED — over the cap`
  proved the agent was stopped but not what the cap *was*: an operator who set
  it to a million produced a record indistinguishable from one who set it to
  five. Sealing the policy is what makes "the agent did not overspend"
  checkable, and until this release it was not.
- **The spec contradicted our own records.** `SPEC.md` enumerated `outcome` as
  `ACCEPTED` or `REFUSED` while shipped records already carried `POLICY`,
  `COVERED`, `UNCOVERED` and `NOT TESTABLE`. Anyone implementing strictly from
  that line and rejecting unknown values would have called a valid record
  tampered — the one accusation this format must never make by accident.

- **`guard` handles `async def`.** Calling an `async def` does not run it — it
  builds a coroutine — so the wrapper stamped `ACCEPTED` and spent the budget
  the moment the function was *called*. A caller who never awaited the result
  left a receipt saying a payment was authorised when nothing had happened.
  Refusals were unaffected, which made it worse: it only ever erred in the
  flattering direction, and over-reporting success is the exact failure this
  library exists to prevent. The async path now decides inside the coroutine,
  so nothing is recorded until somebody awaits it.

### Changed

- **`Chain.stamp` no longer re-verifies the whole chain on every append.** It
  did, which is O(n²): 28 seconds to write four thousand receipts, and an agent
  in a loop reaches four thousand. Verification is now amortised — every stamp
  still verifies everything below 64 receipts, and above that the full pass
  happens at doubling points while each append checks the new tail. Twenty
  thousand receipts now take 0.16s.

  The practical difference: a receipt edited **in place** on a long chain is
  caught within one doubling rather than on the very next append. `verify()`,
  `save()` and `load()` always check everything, so nothing unverified reaches
  disk or comes back off it.

- **`Policy` operations are atomic.** `check` → seal → `commit` now runs under a
  re-entrant lock. Two callers could each be inside the cap on their own reading
  and over it together; CPython's GIL made the window small enough that eight
  threads never reproduced it, which is luck rather than a guarantee.

- **`guard` reads `amount` and `payee` out of `**kwargs`.** A tool written as
  `def run(**kw)` — how most tool-calling frameworks shape a handler — used to
  raise `TypeError`, because the arguments were collected into a nested dict and
  the guard saw a function with neither.

### Clarified — not a format change

- **`SPEC.md` §4a: `outcome` is an open vocabulary.** Producers MAY use any
  ASCII value. Verifiers MUST verify **seals, not vocabulary**, MUST NOT report
  an unknown outcome as a broken chain, and SHOULD NOT colour it as a failure.
  No seal computed under the old wording differs under the new one.

### Compatibility

Additive only. `Chain`, `canonical`, `seal`, `verify` and `assert_ascii` are
unchanged, every 1.0.0 chain still verifies, and every 1.0.0 program still runs.
A policy-sealed chain is an ordinary chain whose first entry happens to be a
policy — 1.0.0 verifies it correctly without knowing what it is.

---

## [1.0.0] — 2026-09-06

First public release.

### Added

- `canonical`, `seal`, `verify`, `assert_ascii` and `Chain`: the receipt format
  and its hash chain. Sorted keys, `","`/`":"` separators, non-ASCII escaped,
  `sha256(canonical(receipt without seal) + prev)`.
- `NonAsciiInReceipt` and `BrokenChain`, so the two ways a chain goes wrong are
  distinguishable by type rather than by reading a message.
- 16 conformance vectors shipped inside the package, runnable offline with
  `python -m knowyouragenticai_receipts selftest`.
- `verify` and `example` subcommands.

### Notes

MIT. **Zero dependencies**, stdlib only — a format meant to be re-implemented
should not oblige anyone to adopt a dependency tree to check it.

[1.1.0]: https://github.com/dominicrume/cantor8_kya_rails
[1.0.0]: https://pypi.org/project/knowyouragenticai-receipts/1.0.0/
