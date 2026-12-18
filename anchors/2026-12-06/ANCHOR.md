# KYA Receipt Chain: External Anchor (receipts 1 to 4)

**Anchored at:** 2026-12-06T02:12:47Z (UTC)
**Chain head seal:** `4beb8effae122b4084b89a648d9a6abf04acefa1d49e599aa67bcb5c8d5bb5b9`
**Outcome digest:** `ee656689a92694e424ef0df02adc90bea32831ad6b7077e4caa3f1174d0a2eb7`
**Disclosure spec:** `know-your-agenticai-disclosure` v1.3
**Receipts in chain:** 4
**Disclosed entries:** 2 (every entry whose outcome is not ACCEPTED)
**Previous anchor:** `anchors/2026-11-26/` (1 receipt, head `b791627b001ffd1d38b44e08048dfeab42a896d0d250eb13dce386241f09b01c`)

---

## What this file is

This is the second external anchor of the same KYA Receipt Chain. The chain is a tamper-evident log of actions and refusals produced by the `knowyouragenticai-receipts` package (https://pypi.org/project/knowyouragenticai-receipts/).

The verifier can prove no entry was edited. It cannot by itself prove no entry was deleted from the end. Publishing the head seal in a public, append-only place (a Git commit) closes that limit from this point on: a later deletion from the tail shows up as a divergence from this anchor.

The chain grew from 1 receipt to 4 on 2026-11-26. This anchor was published on 2026-12-06. For those ten days receipts 2 to 4 had no external anchor. That gap is stated here and not hidden.

## The chain at this anchor

| n | at (UTC) | what | amount | payee | rule | outcome | seal |
|---|---|---|---|---|---|---|---|
| 1 | 2026-11-26T02:09:16Z | code review support_tools.py | 6 FINDINGS | production | no_critical_to_production | **REFUSED** | `b791627b...` |
| 2 | withheld | withheld | withheld | withheld | withheld | ACCEPTED | `e70c74fe...` |
| 3 | 2026-11-26T05:32:04Z | code review: support_tools.py | 6 FINDINGS | ship-gate | no_critical_to_production | **REFUSED** | `8ad9c5e5...` |
| 4 | withheld | withheld | withheld | withheld | withheld | ACCEPTED | `4beb8eff...` |

Full seals and the linking `prev` values are in `ANCHOR.disclosure.json` beside this file.

Plain reading: an agent reviewed `support_tools.py` twice, found 6 security findings each time, and refused to pass the code on. Two other reviews were accepted and their contents are withheld. Receipt 1 is unchanged from the first anchor, so the new chain extends the old one and does not replace it.

## How to verify independently

```
pip install knowyouragenticai-receipts
kya mcp   # or import the verifier library directly
```

Pass `ANCHOR.disclosure.json` from this directory to `kya_verify` and confirm the head returned matches the seal above. Then confirm that entry 1 here carries the same seal as the head in `anchors/2026-11-26/`.

## Honest limits

- Tamper-evident for mutation: an edit to a sealed entry breaks the chain and the verifier reports the break.
- Tamper-evident for truncation only from the time this anchor became public.
- The format is unsigned. A chain built from scratch by someone else would also verify. The anchor shows what the head was at a point in time, not who wrote it.
- Accepted entries are withheld because an accepted action may be confidential. All refusals are disclosed in full.
- The outcome digest is a hash of the outcome column across the whole chain, including withheld entries. It lets a third party confirm the shape of the chain without seeing the withheld contents.
- A static code scan with zero findings is not a security audit. An ACCEPTED receipt records that the scan read zero, nothing more.
