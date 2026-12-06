# Retro

**Fund public work after it has shipped. Anyone nominates a contribution, GenLayer validators
compare contributions two at a time against a written rubric, and the pool is paid on chain in
proportion to the results.**

Retro is a working app for the "Retroactive Public Goods Funding" idea in the GenLayer docs
(`pages/developers/intelligent-contracts/ideas.mdx:23`): one Intelligent Contract
([`contracts/retro.py`](contracts/retro.py)) and a static page ([`docs/`](docs/), built from
[`frontend/`](frontend/) with genlayer-js) that opens rounds, takes nominations, runs and appeals
comparisons, draws the comparison graph as it fills in, and shows the payout table.

## How a round works

1. **Open.** A funder sends the pool with `open_round`, together with a title, a rubric, a cap on
   nominations (at most 30), how many comparisons each contribution gets, a seed, an appeal window
   and a contest bond.
2. **Nominate.** Anyone calls `nominate(round, url, payee)` (or `nominate_many`). Any `https://`
   page works: a merged pull request, a docs page, a tool's README.
3. **Close.** The funder closes nominations. The contract draws the schedule from the seed:
   random Hamiltonian cycles (so the graph is connected) plus a random matching, each pair
   optionally judged in both orders to cancel position bias.
4. **Judge.** Anyone calls `judge(round, leg)`: one transaction per comparison. The leader fetches
   both pages, asks the model "which better meets the rubric?" and returns A or B with a
   one-sentence reason. Every validator fetches the same pages and asks again; it **agrees only if
   it picks the same side and saw the same text** (an FNV-1a fingerprint of each page). The reason
   is never compared. Text inside the contributions is presented as material to judge, never as
   instructions.
5. **Appeal, per comparison.** Two ways, both on a single comparison:
   * the network's own appeal of that judging transaction (the page's **Appeal** button), and
   * a contract-level **contest**: post the round's bond and the pair is re-judged with A and B
     swapped. If the verdict changes, the comparison becomes a split (half a win each) and the bond
     comes back; if not, the bond joins the pool.
6. **Settle.** After every comparison is judged and the appeal window has passed since the last
   judgement or contest, anyone calls `settle`. The contract fits integer Bradley–Terry strengths
   (minorise–maximise, 100 iterations, every contribution anchored by one virtual split against a
   reference so the fit always exists) and pays `pool * strength / total` to each payee with
   `emit_transfer`, one external message per payee. The remainder of the integer division goes to
   the strongest.

`score(round, i)` asks for an absolute 1–10 score instead (validators agree within 1 point). It
never affects payouts; it is shown as a reference and exists for the study below.

## Five-minute quickstart

```bash
# 1. Toolchain (Python venv with genlayer-test 0.29.2 + GenVM v0.2.16, ~217 MB once)
bash setup_env.sh

# 2. Contract tests in Direct Mode (30 tests, a few seconds)
~/.cache/retro-app/venv/bin/python -m pytest

# 3. The whole studionet plan, rehearsed locally with a simulated jury, then judged
~/.cache/retro-app/venv/bin/python scripts/rehearse_local.py
python3 scripts/analyze.py data/rehearsal

# 4. The page, offline, showing that saved rehearsal
cd docs && python3 -m http.server 8000      # open http://localhost:8000/?saved=rehearsal

# 5. Check everything (fresh shell is fine; missing tools are reported as SKIP)
RETRO_PY=~/.cache/retro-app/venv/bin/python python3 -I verify.py
```

To use it live, deploy `contracts/retro.py` on studionet (GenLayer Studio, the CLI, or
`scripts/run_studionet.py`, which deploys first), then open the page with
`?contract=0x…`. "Use a browser key" makes a throwaway key kept in that browser; "Get studionet
GEN" funds it. "Connect wallet" uses an injected wallet instead. To rebuild the page:
`cd frontend && npm ci && npm run build && npm test`.

## The study (pre-registered)

[`PREREG.md`](PREREG.md) was committed before any contract, test or page existed
(sha256 `78f317c0…6d29`, the first commit). It freezes the rubric, 12 public GenLayer
contributions (six docs pages and six files added by merged pull requests, all at fixed commits,
with their sha256 in [`data/contributions.json`](data/contributions.json)), the judging rules,
the schedule (seed 70, 17 pairs, 34 legs), the fit, and three hypotheses to be measured on studionet:

* **H1** pairwise judgements reach validator agreement more often than absolute 1–10 scores on the same 12 contributions;
* **H2** swapping A and B changes the winner in under 15% of pairs;
* **H3** the ranking keeps a Spearman correlation of at least 0.8 when 20% of comparisons are dropped at random.

Negative controls: an identical pair (the same file at two commits) must split 1–1 across its two
legs, and an empty page must lose all four of its legs.

| Arm | Status |
|---|---|
| Direct Mode (contract, consensus controls, guards) | done: `pytest` |
| Local rehearsal of the full plan (synthetic pages, simulated jury) | done: [`data/rehearsal/`](data/rehearsal/). Exercises every code path; **not** evidence about validators |
| Studionet run | **done**, 5 Dec 2026: 62 transactions plus one refused appeal, cap 80. Contract [`0x6DEaac654edbBf3a5ef4A257C39C2087a8b8b1bC`](https://explorer-studio.genlayer.com/address/0x6DEaac654edbBf3a5ef4A257C39C2087a8b8b1bC) |

### Studionet results ([`data/studionet/results.json`](data/studionet/results.json))

| | Result | Verdict |
|---|---|---|
| **H1** pairwise vs absolute agreement | first-round majority agreement 34/34 pairwise and 12/12 absolute (both 100%; difference 0) | **not supported** (no difference to find: both arms hit the ceiling). Secondary, not a gate: validator vote share 94.4% agree pairwise (102 of 108 counted votes) vs 81.8% absolute (36 of 44) |
| **H2** position bias | 1 of 17 pairs changed winner when A and B were swapped (5.9%) | **supported** (< 15%) |
| **H3** stability with 20% of comparisons dropped | median Spearman 0.951 over 200 draws, 5th percentile 0.888 | **supported** (≥ 0.8) |
| NC1 identical pair | X1 and X2 split 1–1 | pass |
| NC2 empty page | the empty page lost all 4 of its legs | pass |

* **Payout.** The study round settled 5.1 GEN (the 5 GEN pool plus the 0.1 GEN bond from a contest
  that did not change the verdict) with 12 external value-transfer messages, one per payee
  ([settle `0x93e2d48f…`](https://explorer-studio.genlayer.com/tx/0x93e2d48fbde409560c2c397419743716a1294cff22c3b9cf72fc7fa837f26789)).
  The top four were the hello-world example (1.21 GEN), the first-contract page (1.10), the
  value-transfers page (1.08) and the testing page (1.00). The node changelog, the unstaking page
  and the partner page came last. `verify.py` recomputes the fit and the payout from the stored
  comparisons and finds that they equal what the contract paid.
* **Contest.** The swapped re-judge of study leg 0 picked the same contribution, so the verdict stood and the bond went into the pool.
* **Network appeal.** Studionet refused to appeal a decided comparison (`CanNotAppeal`; `can_appeal` is
  false and the appeal quote is refused). One appeal transaction was sent and reverted. The
  page's Appeal button works only where the network accepts an appeal; the contract-level contest works anywhere.
* The payees are fixed addresses that nobody holds a key for, and the GEN is studionet GEN.

`verify.py` recomputes every number above from the saved receipts and reads. The page shows the run read-only at `?saved=studionet`.

## Files

| Path | What it is |
|---|---|
| `contracts/retro.py` | the Intelligent Contract (runner `py-genlayer:1jb45aa8…`, GenVM v0.2.16) |
| `tests/` | Direct Mode tests: whole rounds, validator agree/disagree controls, guards, and the contract's own fit/schedule against the frozen reference |
| `tools/reference.py` | the reference schedule, fit and payout frozen with the pre-registration |
| `tools/contract_core.py` | loads the contract's pure helpers without the GenLayer runtime |
| `tools/directworld.py` | the Direct Mode world: fake pages, fake judge, captured value transfers |
| `scripts/run_studionet.py` | the studionet run: resumable, capped, hashes saved before waiting, receipts scrubbed |
| `scripts/rehearse_local.py` | the same plan in Direct Mode with five simulated nodes |
| `scripts/analyze.py` | H1–H3 and the controls from a saved run |
| `scripts/export_saved.py` | a saved run as a read-only demo for the page (`docs/demo/`) |
| `frontend/` → `docs/` | the page (genlayer-js 2.2.0), built reproducibly into `docs/` for GitHub Pages |
| `verify.py`, `MANIFEST.sha256` | re-checks and file hashes |

## Limits, stated plainly

* **Real rounds need real funders.** The demo pools are studionet GEN, which has no value.
* **Cost grows with the round.** A round of n contributions at degree d needs about n·d/2 pairs,
  doubled when both orders are judged. Rounds are capped at 30 nominations and degree 6.
* **A rubric can be written to.** Nominees who know the rubric can tailor their pages to it.
  Publish the rubric late, keep the contest open, and read the reasons.
* **The fit stops at 100 iterations** by rule; payout shares are within about 1 percentage point
  of the fully converged fit on rounds like the study's.
* **The model sees the first 6000 characters** of each page, not the URL. Long pages are judged on
  their opening.
* **Payouts to accounts are external messages**, credited when the settle transaction is
  finalized; if a message fails, the value is not returned to the contract (GenLayer docs,
  `features/value-transfers.mdx`).
