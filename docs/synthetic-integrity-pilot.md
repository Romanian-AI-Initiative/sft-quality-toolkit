# Synthetic benchmark integrity pilot (RAI-S01-DI-03)

**Status: candidate for G2–G4 review.** This is a synthetic-only reference harness (protocol section 1.2). It is not a toolkit feature, a release, or an audit of real data. It supports [evaluation#3](https://github.com/Romanian-AI-Initiative/evaluation/issues/3).

Specification: [G4 protocol v0.1.3-draft](https://github.com/Romanian-AI-Initiative/evaluation/blob/0e62acf6424f1587cc96f6a4c4962425f260d514/docs/data-integrity-protocol.md). G4 [accepted it for the preliminary synthetic pilot](https://github.com/Romanian-AI-Initiative/evaluation/pull/11#pullrequestreview-6565131571). G2 approval of this implementation and any production use are separate decisions.

## Reproduce

From the repository root, with Python 3.10+ and no installation:

```sh
python3 -B -m pilots.synthetic_integrity
python3 -B -m unittest discover -s tests -v
```

The first command takes no arguments, so it cannot be pointed at other data. It prints a JSON report to standard output. Exit codes: `0` every control as expected, `1` a control differs, `2` could not run, the output could not be written or the input changed, `3` a defect in the harness (a traceback and no report).

- `technical`: input SHA-256, configuration versions, and expected and observed results per control. Equivalent runs give the same content.
- `run`: command, toolkit baseline, current commit, whether there are uncommitted changes, SHA-256 of the harness, Python and Unicode versions, and `inputs_unchanged`, which covers the time until the report was built. The input is checked once more after the report is written; only the exit code shows that result.

Unlike the toolkit's own reports, `technical` contains fixture text. This is acceptable only because the fixtures are artificial.

### Do not redirect output to the fixture

The harness follows the toolkit's rule: it refuses to run (exit `2`) if standard output or standard error is the fixture, also through a hard or symbolic link. With `>>` and `2>>` this leaves the fixture unchanged. If standard error is the fixture, the refusal is silent, because a message would be written into it.

Some cases cannot be prevented:

- With `>` or `2>`, the shell empties the file before Python starts. The harness still refuses to run, but **the content is already lost**. It can be restored from Git only once it has been committed.
- Errors from Python itself before the check, for example a failed import, can still be appended with `2>>`.
- Output that reaches the fixture through another program, such as `| tee -a`, cannot be recognized in advance. The check after writing normally returns `2` (visible only with `set -o pipefail`), but the fixture has already changed, and a program that writes later can be missed.

## Files

- `pilots/synthetic_integrity.py`: the harness, outside the installed package. From the toolkit it reuses only the strict JSON checks and the output alias check.
- `pilots/fixtures/synthetic_controls.jsonl`: inputs and expected results, one control per line. These are **artificial software fixtures**: never use them as training or benchmark data. `data-01` to `data-04` keep the strings and labels of the [G4 controls](https://github.com/Romanian-AI-Initiative/evaluation/blob/0e62acf6424f1587cc96f6a4c4962425f260d514/examples/controls.jsonl) (`g4_label`).
- `tests/test_synthetic_integrity.py`: automated tests.

## What runs

| Part | Configuration | Controls |
|---|---|---|
| Reference extraction (3.1) | `ro-gsm8k-reference-v1` | `MAP-01` to `MAP-07`, `map-lf-crlf` |
| Exact match on question, solution, final answer | `exact-v1` | `data-01`, `data-02`, `data-08a`, `data-08b`, `VAL-02`, `VAL-09`, `VAL-10` |
| Normalized match on question, solution | `ro-text-v1` | `data-03`, `data-05`, `VAL-01`, `VAL-03` |
| Trigram Jaccard candidates, inclusive 0.60 | `ro-text-v1/trigram-jaccard-0.60-exploratory` | `data-04`, `data-06`, `data-07`, `data-09`, `VAL-04` to `VAL-07` |
| Coverage and interruption | `exact-v1` | `VAL-08`, `INT-01` to `INT-04` |

`map-lf-crlf` is the shared example from protocol section 7.1. `data-08` is split into its two variants. The `INT` controls are new in this pilot.

The fixture is validated completely before any control runs. A missing required control, an unknown key or kind, or an expectation that would not check anything stops the run with exit `2`.

The 0.60 threshold is exploratory and not calibrated. It is decided on the integer `intersection` and `union`; `score` is their unrounded quotient, for reading only. Final answers are compared by exact string equality only; `5.600` and `5600` are different strings here, which says nothing about their numeric value.

## How to read results

- `match` belongs to one pair and is `null` unless that comparison was executed.
- `scope_match` belongs to one evaluation unit, field and method. It is `true` after any valid hit, `false` only if every training unit in a nonempty declared scope was compared without a hit, and `null` otherwise.
- `status` says what was executed; coverage `status` says how much of the declared scope that represents. An excluded training record leaves the execution `executed` but the coverage `partial`.
- Eligibility is separate from execution: `ineligible_reason` (summaries) and `eval_ineligible_reason` / `train_ineligible_reason` (pairs) say why a field cannot be compared, whatever the `status`.
- Coverage counts `excluded` by eligibility. The counts from `executed` to `failed` contain eligible units only, so they add up to `eligible`. `disabled_reason` is set if the method did not run at all; coverage `partial` then does not mean that something was compared.
- `text_*` counts cover question and solution, including approximate candidates. Shared final answers are counted separately.
- `contamination_verdict` and `review_outcome` are always `null`: the harness does not decide them.

### Order of states

The first matching rule decides the `status` of a pair:

1. Method disabled, or not used for final answers by policy: `not_run`.
2. Field ineligible on either side: `excluded`.
3. Unit blocked: `blocked`.
4. Run already interrupted: `not_run`.
5. Otherwise the pair is compared: `executed`, or `failed` if this comparison was interrupted.

So a missing final answer is `excluded` for the exact method and `not_run` for the other two. The protocol says that these two are `not_run` by policy (section 4), but it does not give an order for a disabled method on an ineligible field. **This order needs G2–G4 confirmation.**

### Proposed rule for interrupted runs

This rule comes from the G4 review of PR #11. It is a **proposal for G2–G4 agreement**, not adopted policy.

- `partial`: the unit has at least one valid result, but its planned comparisons did not all complete.
- `failed`: a comparison was attempted for the unit and no valid result exists.
- `not_run`: the run stopped before the unit was attempted.
- Every unit has exactly one of these statuses. `run_status` and `interruption` report separately that the run stopped, where and why.

For the example in the review (an error after 60 of 100 comparisons), the unit is `partial`: 60 pairs are `executed`, 1 is `failed` and 39 are `not_run`.

Only the deliberate `SyntheticInterruption` of the controls counts as an interruption. Any other error is treated as a defect: exit `3`, no report, and no `partial` or `failed` status. Which real operational errors should count as interruptions is open.

Two choices here go beyond the protocol text and need confirmation:

1. If an eligible training unit is `blocked`, the evaluation unit is `partial`, even though every unit that was available was compared (`VAL-08`).
2. If no training unit is comparable, the evaluation unit is `not_run`, or `blocked` if all eligible ones are blocked.

### `data-04` and manual review

Two independent results are checked:

1. Lexical retrieval misses the pair, with intersection/union 4/46.
2. The fixture's `candidate_for_manual_review` label puts it in the manual review queue. This also works with every method disabled, and removing the label removes it from the queue.

The second result follows the label. It is not automatic semantic retrieval.

**Follow-up for G4 (not done here):** `test_overlap_controls()` in the evaluation repository has no branch for `candidate_for_manual_review`, so `data-04` passes through it unchecked. It needs both assertions: no lexical match at 0.60 with counts 4/46, and routing to manual review based on the label.

## Limits and deferred checks

- Synthetic results show how the software behaves on these fixtures. They say nothing about any real dataset or model.
- Every pair is compared and reported. This suits small fixtures, not large inputs.
- `eligibility_unknown` is always 0, because a fixture that cannot be parsed or mapped stops the run.
- `not_run`: `VAL-11` (positional IDs for repeated native IDs, shared or identical files across roles). Repeated references, or one source subset in both roles, are rejected instead.
- `not_run`: the expected-fingerprint mismatch part of `VAL-12`. Repeated runs and unchanged input are checked.
- Not implemented: real benchmark loading, SFT conversation mapping, dataset manifests, threshold calibration and semantic retrieval.
- Real data remains blocked until authorization is confirmed. An independent reproduction by a colleague is still required.
