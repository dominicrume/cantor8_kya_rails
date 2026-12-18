# Pruning past the refusals, measured

Run on 24 November 2026 with `python3 tools/prune_past_the_refusals.py`.
Output of the run is in `prune-past-the-refusals.run.txt` next to this file.

It answers the experiment PREDGE described on forum.canton.network topic 9114
on 17 November 2026, and it is the step `tools/does_the_auditors_copy_survive.py`
said was remaining: prune the owner's node PAST the refusal events, not at
offset 1.

## Result

| | refusals sent | owner's node before | auditor's node before | owner's node after owner prune | auditor's node after |
|---|---|---|---|---|---|
| A. auditor is a choice observer, OWNER pruned | 20 | 20 | 20 | refused: `PARTICIPANT_PRUNED_DATA_ACCESSED` | 20, A-01 to A-20, same order |
| B. auditor is a plain contract observer, OWNER pruned | 20 | 20 | 0 Signal exercises (holds 2 creates, so it was an observer and its node had caught up) | refused: `PARTICIPANT_PRUNED_DATA_ACCESSED` | 0 |
| C. control break: choice observer, AUDITOR's node pruned | 20 | 20 | 20 | 20 (owner untouched) | refused: `PARTICIPANT_PRUNED_DATA_ACCESSED` |
| D. control break: no observer role | 20 | 20 | 0 (holds only the later marker create) | refused: `PARTICIPANT_PRUNED_DATA_ACCESSED` | 0 |

Positions are the refusal numbers carried in each exercise's argument
(`A-01` to `A-20`), because offsets differ between participants. The control
in A ran first: the auditor's node had to read all 20 before any prune, or the
tool prints NOT SETTLED and stops.

C flips A: prune the auditor's own node and it is the auditor who loses the
range while the owner still serves all 20. So the harness distinguishes
"whose node was pruned" and the survival in A is not an artefact of the read
path. D shows an unnamed party receives nothing. B is PREDGE's informee-rule
test: a plain contract observer of the source receives the create but no
non-consuming exercise, before or after pruning.

## The setting, found one change at a time

All three steps were run by hand against the two-participant topology first.

1. **Default config.** Ledger end 33, `find_safe_offset()` returned `Some(1)`.
   `prune(33)` was refused `OFFSET_OUT_OF_RANGE: prune_up_to needs to be before
   ledger end`. `prune(32)` and `prune(20)` were refused
   `UNSAFE_TO_PRUNE ... due to ACS background reconciliation`, unchanged after
   waiting several minutes.
2. **Synchronizer `reconciliationInterval` from 1m to 1s**, then a few creates.
   The refusal became `UNSAFE_TO_PRUNE ... due to max deduplication duration of
   168h` (ledger end 44, `prune(20)` and `prune(43)`, safe offset still
   `Some(1)`). Two things changed here, the parameter and the traffic, and they
   were not separated. Waiting with no traffic left the reconciliation refusal
   in place for 141 seconds, so traffic is needed.
3. **`init.ledger-api.max-deduplication-duration = 1s`** on the participant
   (restart, in-memory state reset). The same refusal now read `due to max
   deduplication duration of 1s`, which shows the key took effect. The safe
   offset moved with the ledger (`Some(77)` at end 85), `prune(end - 1)` was
   still refused inside the 1s window, and `prune(find_safe_offset())`
   succeeded.

Documentation, read 24 November 2026:
<https://docs.canton.network/overview/reference/pruning> says a participant:
"Never deletes its most recently observed transaction in the deduplication
window, which has a configurable length `ledger-api.max-deduplication-duration`."
It adds that "the minimal retention period for pruning is at least the configured
maximum deduplication period." The page does not give the participant's config
path. `init.ledger-api.max-deduplication-duration` was taken from the 3.4
Scaladoc class name `ParticipantInitConfig.ParticipantLedgerApiInitConfig` and
confirmed only by the error text changing from 168h to 1s.

## What the setting is, plainly

**TEST-ONLY.** It lives in `two-prunable.conf`, an overlay for a throwaway
in-memory node. A node that holds real data must keep Canton's default
(168h), because a short window lets whoever operates that node delete recent
history. It is set per node, so on a real network each operator decides for
their own participant; that is the property under test, not a recommendation.

## Limits

Two participants, one synchronizer, in-memory storage, Canton Community
3.4.11, one laptop, one run of 20 refusals per scenario. Not a shared network
and not under load. The window was 1s on both nodes. This shows what pruning
does once an operator has chosen a short window. It does not show that a
production operator would, and it does not test the pairwise-commitment
condition the pruning reference describes (a participant prunes at time t only
after matching commitments from its counter-participants, which an operator
can configure not to wait for).
