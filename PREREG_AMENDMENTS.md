# Changes and decisions after the pre-registration

No frozen rule (rubric, contributions, judging rules, schedule, fit, payout, hypotheses, controls,
measures, budget) has been changed since `PREREG.md` was committed.

Details the pre-registration left open, fixed before any studionet transaction:

1. **Order of the run.** The 12 absolute scores are interleaved with the 34 comparisons (one score
   after every third comparison) so both arms of H1 run over the same hours. The network appeal of
   study leg 1 is sent as soon as that leg is decided. Both are in `scripts/run_studionet.py` (`plan()`).
2. **Amounts.** Study pool 5 GEN, control pool 0.3 GEN, contest bond 0.1 GEN, appeal window 300 s
   for both rounds. Studionet GEN only.
3. **Payees.** `0x` + the first 20 bytes of `sha256("retro-app demo payee " + id)`, so no one holds
   their keys (`payee()` in the run script).
4. **Round ids.** The run reads the round id back with `get_rounds` (matched by title) rather than
   parsing the transaction's return value.
5. **TreeMap key type.** `genvm-lint` 0.11.0 requires a comparable key type, so rounds are keyed by
   `u32` rather than `u64`. This changes no rule.

During the studionet run:

6. **The network appeal of study leg 1 was refused.** Right after leg 1 was decided, studionet's
   appeal quote answered `CanNotAppeal` and the appeal transaction reverted on the EVM side
   (`0xd63b37d8…0e8d`, recorded in the run as `reverted_evm_tx`). The run script was then changed
   to check `can_appeal` first and record a refusal instead of sending. It counts against the cap
   as one step. The other 62 planned transactions ran as planned. No comparison needed a retry.

Observed while testing, reported rather than changed:

* **The fit stops at 100 iterations by rule.** On 12-contribution rounds shaped like the study's,
  the payout shares it gives are within 1 percentage point of the fully converged fit (worst case
  0.64 points over 200 simulated rounds; `tests/test_core.py::test_fit_close_to_converged`). The
  payout is defined by the frozen rule, so it stays.
