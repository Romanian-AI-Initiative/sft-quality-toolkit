# SFT shared contract — discussion draft

**Status: proposal, not an adopted schema or release policy.** This draft consolidates Karina's schema and rubric proposal ([Issue #2][issue-2]), the clarifications in her [review of PR #3][pr3-review], and the [`pax-k/rai` interoperability guide][interop], pinned at commit `bb4a46d`. Karina's review states a contributor's position: pax-k and the other groups have not confirmed it. Nothing here changes what the toolkit validates today.

Labels used below:

| Label | Meaning |
| --- | --- |
| **Existing** | Implemented in this toolkit (v0.1.2). |
| **Proposal** | Suggested by a contributor; not adopted by the team. |
| **Candidate** | Implemented in `pax-k/rai` at the pinned commit; not part of this toolkit. |
| **Pending** | Needs a team decision. |
| **Future** | Would be needed before admission into the human-authored SFT training corpus; not a current check. |

## 1. Canonical record format

**Existing.** The CLI audits JSONL records with a non-empty `messages` list of `role` and text `content`: an optional first `system` message, then alternating `user` / `assistant` turns ending with `assistant`. Text only. See the [README](../README.md#provisional-input-contract).

**Proposal.** Issue #2 and the interoperability guide both use `messages`, so it is the converging candidate for the canonical format. Any extension should keep records that pass today's structural audit passing that audit. This compatibility is structural only: it does not mean that such records will satisfy a future, stricter training-release policy.

**Proposal: instruction/input/output adapter.** Such data would be converted by an explicit, separate step, never silently during an audit. Issue #2 asks for the original to be kept. Karina's review prefers keeping it in the same record: the original `instruction`, `input` and `output` fields stay unchanged inside an `original` field of the converted record. (This field is unrelated to the value `original` proposed for `source` in section 2.)

**Pending:** whether to build the adapter at all, how `instruction` and `input` are joined into `messages`, how the source format and the conversion are recorded, and whether `original` stays in a training release. Today the toolkit ignores an `original` field: its text is not checked and does not count towards duplicate or overlap identity. Any masking or filtering of `messages` would therefore also have to consider the copy in `original`.

**Candidate, training side only.** `pax-k/rai` also accepts a `tool` role, `tool_calls`, a top-level `tools` list and `reasoning_content`. This toolkit does not support them:

- a `tool` role is reported as `INVALID_ROLE`, and a message without text content as `INVALID_CONTENT`;
- other extra message fields, including `reasoning_content`, are ignored: they are not checked and do not count towards duplicate or overlap identity.

Supporting them needs a separate compatibility review, including how conversation identity is defined.

## 2. Metadata contract

**Existing.** Metadata is optional. `--require-field NAME` checks only that a top-level field is present and non-empty. It does not check types, vocabularies or nested fields. It reports `null` and `[]` as missing, so `--require-field reviews` would reject a pending record with an empty review list.

**Proposal.** Issue #2 lists the first nine fields below as required, and separately defines `review_status` and `reviews`. Types marked † are suggested by this draft or by the candidate implementation, because Issue #2 does not state them. Values come from Karina's review.

| Field | Proposed type | Purpose and proposed values | Still open |
| --- | --- | --- | --- |
| `schema_version` | string † | Contract version of the record. | Version format and compatibility rules. |
| `id` | string † | Stable, unique record reference. | Who assigns it and how; whether it changes after a revision. |
| `language` | string † | Main language, as an ISO 639-1 code; initially only `ro`. | Multilingual records, deferred by Karina. |
| `domain` | string † | Subject area; see the vocabulary below. | Team agreement. |
| `source` | string † | Origin of the content; see the vocabulary below. | Team agreement; how to cite a specific source. |
| `license` | string or `null` † | Licence declared for the record: `CC-BY-4.0` or `CC0-1.0`. `null` only while `pending`. | Team agreement; consent evidence. |
| `author` | string † | Pseudonymous author ID. | ID assignment; controlled storage of identities. |
| `creation_method` | string † | How the content was produced; see the vocabulary below. | Team agreement; how human authorship is declared. |
| `requires_specialist` | boolean † | Marks content for specialist review. Must be `true` for `legal`, `medical` and `financial`. | Who sets it; when other domains need it. |
| `review_status` | string | `pending`, `needs_revision`, `accepted` or `rejected`. | Who may change it, and how changes are recorded. |
| `reviews` | list of objects | Individual human reviews, including specialist decisions (section 3). | Fields for flags and arbitration. |

**Proposed pilot vocabularies** (Karina's review):

| Field | Values |
| --- | --- |
| `language` | `ro` |
| `domain` | `general`, `education`, `technical`, `legal`, `medical`, `financial`, `other` |
| `source` | `original`, `public_domain`, `licensed`, `synthetic_software_fixture` |
| `creation_method` | `human_written`, `human_translated`, `synthetic` |

`synthetic` and `synthetic_software_fixture` are for software fixtures only, never for training data.

**Licence.** Karina proposes keeping the name `license`. Issue #2 requires the author's agreement to CC BY 4.0 or CC0; otherwise the record is not used for training. Karina's review allows `license: null` only while the record is `pending`, and explicitly not when it is `accepted`. Read literally, this also excludes `null` for `needs_revision` and `rejected`; the team should confirm that reading, since a record may be rejected precisely because no licence was obtained.

**Valid metadata is not authorization to train.** A well-formed record can still lack consent, legal rights or a completed review. A `license` value is only a declaration: it does not prove that the declarant held the rights or that the author consented. The same applies to `source` values such as `public_domain` or `licensed`. A `null` or unknown licence never implies permission. The form of rights and consent evidence is **pending** with G6. Consent and identity records should be kept separately, with controlled access.

## 3. Human review rubric

**Proposal**, from Issue #2 and Karina's review. Issue #2 describes the thresholds as indicative. The toolkit implements none of this section.

Each reviewer scores four criteria from 1 to 5. The key names come from the candidate implementation.

| Criterion | Key | Question for the reviewer |
| --- | --- | --- |
| Correctness | `correctness` | Is the answer factually correct? |
| Romanian naturalness | `naturalness` | Does it read as natural Romanian? Includes missing diacritics, which the toolkit does not detect. |
| Relevance | `relevance` | Does it address the question? |
| Instruction following | `instruction_following` | Does it do what was asked? |

Each scoring entry in `reviews` holds a `reviewer_id` (not the author), the scores, a comment and the date.

The thresholds apply to the **effective, resolved** scores: one score per criterion, after the calibration rules below and any required arbitration. They do not apply to individual scores that are still in dispute.

| Condition | Proposed status |
| --- | --- |
| Not yet decided, including any unresolved disagreement or unverified eliminatory concern; `reviews` may be empty | `pending` |
| All effective scores are at least 4, and the conditions below are met | `accepted` |
| The lowest effective score is 3 | `needs_revision` |
| Any effective score is 2 or lower | `rejected` |
| A confirmed eliminatory problem: factual errors, text copied from AI, personal data or copyrighted text | `rejected` |

The score rows apply only once nothing is left to resolve.

Scores alone are not enough for `accepted`. The proposed decision also requires:

- the applicable number of scoring reviewers (in the pilot, `min_reviewers_for_accepted: 2`);
- resolution of any required arbitration;
- no confirmed or unresolved eliminatory problem;
- specialist approval, where `requires_specialist` is true;
- a non-null `license` (section 2).

**Eliminatory concern raised by one reviewer.** The record stays `pending` until a third reviewer checks it, or a specialist if the concern is in their domain. If the concern is confirmed, the record is `rejected`. Otherwise it is scored normally.

**Calibration.** In the pilot (the first 20 examples per person), two reviewers score every example. For each criterion:

- a difference of less than 2 points: the lower score is used;
- a difference of 2 points or more: a third reviewer decides **that criterion only**. The other criteria keep the result of the first two reviews. Until then the record stays `pending`, not `rejected`.

All original reviews and scores stay in `reviews[]`, so that agreement between reviewers can be measured. Arbitration adds an entry; it does not overwrite one.

After the pilot, the team decides whether to keep two reviewers or move to one.

**Specialist approval.** It is recorded as an entry in `reviews[]` rather than only as a `specialist_approved` boolean. The entry holds the role (`role: specialist`), `reviewer_id`, domain, decision and date. A specialist who gives no scores does not count towards the two scoring reviewers.

**Still pending:**

- who qualifies as a specialist, and how that is evidenced (G6);
- how author consent is evidenced (G6);
- how eliminatory concerns, their confirmation or dismissal, and single-criterion arbitration are written in `reviews[]`;
- the key names and allowed values for the specialist's domain and decision, and the status after a negative decision;
- whether a specialist who does give scores counts as one of the two scoring reviewers.

At the level of this draft contract, a `pending` record with `"reviews": []` is valid.

**Human decisions and automated checks are separate.** People judge correctness, naturalness, relevance, authorship and specialist accuracy. A future validator could only check consistency: score ranges, reviewer different from author, or a status that matches the recorded scores. It must not assign human scores, resolve disagreements or change a review status; Karina's review agrees with this limit. A consistent record is not necessarily a good one.

## 4. Interoperability

### Proposed responsibility boundary

| Component | Proposed role | Would not do |
| --- | --- | --- |
| SFT Quality Toolkit | Read-only audit; bounded reports without raw text. | Change data, decide reviews or authorize training. |
| Training preparation (`pax-k/rai`) | Format adapters, normalization, personal-data masking, filtering and release enforcement. | Replace human review or consent evidence. |
| Shared zero-dependency components | Text functions, rubric checks and test vectors, using only the standard library. | Enter this repository before licensing and attribution are clarified. |

The guide proposes [`text.py`][rai-text] and [`quality.py`][rai-quality] as the shared components. `pax-k/rai` is published under Apache-2.0, while this toolkit's licence is still pending. No external code is copied or vendored here.

### Differences to align

**Existing toolkit behaviour (v0.1.2).** The toolkit checks none of the metadata or review rules below. `--require-field` tests only that top-level fields are present and non-empty. The toolkit's own fixtures are marked with `provenance: "synthetic_software_fixture"`.

In the table, "Karina's proposal" combines Issue #2 with the PR #3 review. "Candidate" is the behaviour read in the source at the pinned commit; it was not executed for this draft. **pax-k has not yet confirmed any of the proposed changes**; Karina's review asks for that confirmation.

| Topic | Karina's proposal | Candidate (`pax-k/rai`) | Pending |
| --- | --- | --- | --- |
| Required reviewers | Two scoring reviewers in the pilot: `min_reviewers_for_accepted: 2`. | The same setting exists but defaults to 1; configurable. | Whether the pilot configuration sets 2; the number after the pilot. |
| Tie-breaker | The third reviewer decides only the disputed criterion. | The last review marked `is_tiebreaker` replaces the scores for **all** criteria. With three or more reviews and no marker, the lower median is used. A review that does not score all four criteria is an error. | Per-criterion arbitration and how it is written. |
| Unresolved disagreement | The record stays `pending`, not `rejected`. | A `pending` record gets only a warning; an `accepted` one gets an error. For other statuses the expected status is still computed from the lower scores, so scores of 2 and 4 imply `rejected` before arbitration. | Whether the expected status is withheld until arbitration. |
| Eliminatory flags | One reviewer's concern keeps the record `pending` until a third reviewer or a relevant specialist checks it. Confirmed: `rejected`; otherwise scored normally. | An optional `eliminatory_flags` field per review. By default one flag implies `rejected` for any status except `pending`, and a tie-breaker does not clear it. | How confirmation and dismissal are recorded. |
| Specialist approval | An entry in `reviews[]` with role, reviewer ID, domain, decision and date. Without scores, it does not count as a scoring reviewer. | A single `specialist_approved` boolean, without specialist ID, date or scope. A `reviews` entry without scores is not counted, but is reported as an error. `strict_release` alone drops only an explicit `false`; the optional rubric check also rejects a missing value when the status is `accepted`. | Entry format; qualifications. |
| `requires_specialist` by domain | Must be `true` for `legal`, `medical` and `financial`. | Must be a boolean; not compared with `domain`. | Whether to enforce the link. |
| Vocabularies | Closed lists for the pilot (section 2). | Optional allowlists for `domain`, `source` and `creation_method`, unset by default. `language` only has to be non-empty. | Agreement on the lists and who enforces them. |
| Missing review status | Every record has a `review_status`; only `accepted` indicates approval. | `strict_release` drops a status other than `accepted` only when the field is present in `meta` ([`prepare.py`, lines 391–410][rai-prepare]). This check does not reject a missing status. The optional rubric check does. | Required release settings. |
| Licence field name | `license`. | Training records use `licence`; ingestion accepts both. If both are present, ingestion uses `licence` but the rubric check uses `license`. | One name, or an agreed mapping. |
| Licence values | `CC-BY-4.0` or `CC0-1.0`; `null` only while `pending`. | The same two values by default. `null` or empty is an error for every status, including `pending`. | `null` while `pending`. |
| Metadata position | Not addressed; the examples in this draft use top-level fields, which is all `--require-field` reads. | Ingestion copies pilot fields into `meta`. The rubric check reads top level first, then `meta`, but does not look for `license` inside `meta`. | Top-level or nested. |
| Fixture marker | `synthetic_software_fixture` in `source`, with `creation_method: "synthetic"`. | Recognizes the marker in `source` or `creation_method`, not in the toolkit's `provenance`. Exclusion applies under `strict_release` or the rubric check. | One shared marker and location. |
| Original data in conversion | Kept unchanged in an `original` field of the same record. | The instruction/input/output (`alpaca`) mapping builds `messages` and does not keep the original fields. | Conversion mechanics and adapter. |

The missing-status case is a configuration-dependent integration concern, not proof that the whole training pipeline admits unreviewed records. `strict_release` and `validate_pilot_rubric` are separate settings, both off by default ([`config.py`][rai-config]), and they cover different cases: the rubric check reports a missing status as an error but treats a well-formed `pending` record as valid, while `strict_release` drops `pending`. Which settings a release must use is **pending**.

**Normalization and matching profiles** also differ. Results from different profiles are not comparable unless the profile is named.

| Profile | Text preparation | Matching |
| --- | --- | --- |
| Toolkit v0.1.2 (**existing**) | None. NFC and cedilla issues are reported only; the cedilla code covers precomposed letters, while decomposed forms appear as `NON_NFC_TEXT`. | Exact, whole conversation. |
| G4 `ro-text-v1` (**accepted by G4 for the preliminary Sprint 01 pilot**, [protocol 0.1.3-draft][g4-protocol]) | NFC, cedilla to comma-below, collapsed whitespace. Keeps case, punctuation and operators. | Per benchmark field: exact, normalized, and character-trigram Jaccard at 0.60, uncalibrated and strictly exploratory. |
| `pax-k/rai` (**candidate**) | NFC and cedilla to comma-below, including stacked marks. Prompt matching also ignores case and collapses whitespace. N-gram matching keeps only word characters, with an additional diacritic-folded view. | Exact conversation, normalized prompt and 13-word n-grams; optional near-duplicate search at 0.8. |

For example, the candidate's n-gram view drops operators such as `×` that `ro-text-v1` deliberately keeps. No profile proves that data is free of contamination.

**What G4 has accepted.** [PR #11][g4-pr] is merged. For the preliminary Sprint 01 pilot, its [approving review][g4-review] accepts:

- the reference extraction rules in protocol section 3.1;
- `ro-text-v1` normalization, and the 0.60 trigram threshold for exploratory checks only;
- two independent assertions for `data-04`;
- starting with `data-01` and `data-02` through G2.

Semantic retrieval is outside this sprint, and running on real data still depends on authorization.

This is methodological acceptance for a preliminary pilot. It does not make the profile a toolkit feature or a production standard.

**Integration status.** The synthetic integrity pilot from toolkit [PR #4][toolkit-pr4] is merged at commit `dc0209944f4c789768084f579cf75cfc319e1f16`. Three things remain separate:

- **Synthetic reference harness (merged).** [`pilots/synthetic_integrity.py`](synthetic-integrity-pilot.md) runs the reference extraction, `ro-text-v1` and exploratory trigram rules on its bundled artificial fixtures only. It is outside the installed package and gives no contamination verdicts.
- **Production capability (not available).** The toolkit CLI still performs only exact, whole-conversation overlap checks. Merging the harness does not adopt the profile for production.
- **Real-data authorization (not given).** Running on real benchmarks or SFT data still needs explicit authorization.

G2–G4 agreement on the harness's [proposed reporting rules](synthetic-integrity-pilot.md#order-of-states), alignment with the `pax-k/rai` profile, and any production adoption remain **pending**.

## 5. Synthetic examples

**Both records are artificial software fixtures. They are not human-authored and are never eligible as training or benchmark data.** The IDs, scores and comments are invented.

Four different questions apply to them, and the answer to one does not imply another:

| Question | `fixture-000001` | `fixture-000002` |
| --- | --- | --- |
| Structural validity: valid JSON and passes the default toolkit audit? | Yes. | Yes. |
| Rubric consistency: does the status match the recorded reviews (section 3)? | Yes: no reviews yet, so `pending`. | Yes: the lowest effective score is 3, so `needs_revision`. |
| Metadata validity under Karina's proposal (section 2)? | Yes: `license` is `null` while `pending`. | **No, intentionally:** `license` is `null`, but the status is not `pending`. |
| Eligible for training? | Never: software fixture. | Never: software fixture. |

Only the first row can be checked by the toolkit today; the second and third were checked by hand. Under the candidate `pax-k/rai` rubric check with default settings, neither record is expected to pass, because it rejects a `null` licence for every status and also rejects the fixture marker (not executed).

The default audit does not check the proposed metadata. Requiring all eleven proposed fields with `--require-field` is a different, stricter run: it reports `license` as missing in both examples, and also `reviews` in the pending one.

### Pending record, not yet reviewed

```json
{
  "schema_version": "0.1-draft",
  "id": "fixture-000001",
  "language": "ro",
  "domain": "education",
  "source": "synthetic_software_fixture",
  "license": null,
  "author": "fixture-author",
  "creation_method": "synthetic",
  "requires_specialist": false,
  "messages": [
    {"role": "user", "content": "Câte minute are o oră?"},
    {"role": "assistant", "content": "O oră are 60 de minute."}
  ],
  "review_status": "pending",
  "reviews": []
}
```

### Negative metadata-validation example: `null` licence after review

**This record is deliberately invalid under the proposed licence rule.** A future metadata check should report `license: null` combined with `review_status: needs_revision`. The licence stays `null` because a fixture must not carry invented licence or consent evidence.

Its rubric outcome is a separate matter and is consistent: the reviewers differ by one point on naturalness, so the lower score (3) is the effective one and the proposed status is `needs_revision`.

```json
{
  "schema_version": "0.1-draft",
  "id": "fixture-000002",
  "language": "ro",
  "domain": "education",
  "source": "synthetic_software_fixture",
  "license": null,
  "author": "fixture-author",
  "creation_method": "synthetic",
  "requires_specialist": false,
  "messages": [
    {"role": "user", "content": "Câte zile are o săptămână?"},
    {"role": "assistant", "content": "O săptămână are un număr de 7 zile."}
  ],
  "review_status": "needs_revision",
  "reviews": [
    {
      "reviewer_id": "fixture-reviewer-a",
      "scores": {"correctness": 5, "naturalness": 4, "relevance": 5, "instruction_following": 5},
      "comment": "Comentariu fictiv: răspuns corect.",
      "date": "2026-01-01"
    },
    {
      "reviewer_id": "fixture-reviewer-b",
      "scores": {"correctness": 5, "naturalness": 3, "relevance": 5, "instruction_following": 5},
      "comment": "Comentariu fictiv: formularea poate fi mai firească.",
      "date": "2026-01-01"
    }
  ]
}
```

## 6. Open decisions

The last column suggests who to consult, based on who raised the topic or on the provisional group scopes in [DESIGN.md](../DESIGN.md#integration-boundary). **It assigns no responsibility**; contributors confirm their own involvement. The final schema and any adapters should be agreed jointly with G2, G4 and G6 before being enforced.

"Clarified by Karina" means that her [review][pr3-review] states a position. **It does not mean that the team has agreed.**

| Decision | Clarified by Karina | Still awaiting agreement | Source | Suggested participants (unconfirmed) |
| --- | --- | --- | --- | --- |
| Canonical format and adapter | Use `messages`; keep the source fields unchanged in `original`. | Adoption; conversion mechanics and adapter implementation. | [Issue #2][issue-2], [review][pr3-review], [guide §3][interop] | Karina, pax-k, G2 |
| Support for tools, reasoning and extended roles | — | Everything. | [Guide §3][interop] | pax-k, G2 |
| Record identity and schema versioning | — | ID assignment, IDs after revision, version format and compatibility. | Earlier draft | G2, G6 |
| Metadata vocabularies | Pilot values for `language`, `domain`, `source` and `creation_method`. | Adoption; multilingual records; source citation. | [Review][pr3-review] | Karina, G2, G6 |
| Licence policy | `license`, with `CC-BY-4.0` or `CC0-1.0`; `null` only while `pending`. | pax-k confirmation; `null` for `needs_revision` and `rejected`; rights and consent evidence. | [Review][pr3-review], [`quality.py`][rai-quality] | Karina, pax-k, G6, RAI |
| Top-level or nested metadata | — | Position, and mapping between `license` and `licence`. | [Guide §3][interop], [`quality.py`][rai-quality] | pax-k, G2 |
| Number of reviewers | Two scoring reviewers in the pilot. | pax-k configuration; whether to keep two or move to one after the pilot. | [Issue #2][issue-2], [review][pr3-review] | Karina, pax-k, G6 |
| Arbitration of scores | Third reviewer decides only the disputed criterion; `pending` until then; all reviews kept. | pax-k confirmation; how unresolved and arbitrated reviews are written. | [Review][pr3-review], [guide §5][interop] | Karina, pax-k, G6 |
| Eliminatory concern raised by one reviewer | `pending` until a third reviewer or relevant specialist checks it; `rejected` if confirmed. | pax-k confirmation; how the concern and its resolution are written. | [Review][pr3-review], [guide §5][interop] | Karina, pax-k, G6 |
| Specialist review | Recorded in `reviews[]`; not counted as a scoring reviewer without scores; required for legal, medical and financial content. | pax-k confirmation; qualifications and their evidence; decision values. | [Review][pr3-review], [`quality.py`][rai-quality] | Karina, pax-k, G6 |
| Limits of automated checks | They decide nothing and do not change the status. | Adoption as a shared rule. | [Review][pr3-review] | Karina, pax-k, G2, G6 |
| Release enforcement: which preparation settings a training release must enable | — | Everything. | [`prepare.py`][rai-prepare], [`config.py`][rai-config] | pax-k, G2, G6 |
| One shared fixture marker and where it is stored | `synthetic_software_fixture` as a `source` value. | Alignment with the toolkit's `provenance` marker. | [Review][pr3-review], [`quality.py`][rai-quality], [fixtures](../examples/README.md) | Karina, pax-k, G2 |
| G4 methodological alignment | — | G2–G4 agreement on the merged synthetic harness; alignment with the `pax-k/rai` profile; production adoption. | [G4 protocol][g4-protocol], [PR #4][toolkit-pr4], [guide §4][interop] | G2, G4, pax-k |
| Benchmark versions and held-out data | Held-out data stays outside the public repository; benchmark versions are set with G4. | Datasets and versions; private storage and access. | [Issue #2][issue-2], [review][pr3-review], [guide §4][interop] | Karina, G4 |
| Reuse of shared components | — | Licence and attribution. | [Guide §2][interop], [CONTRIBUTING.md](../CONTRIBUTING.md#licensing) | pax-k, G2, RAI |

**Held-out data must remain outside this public repository**, whatever is decided about its storage and access.

### Future release requirements

**Future**, provisional and for discussion. These proposed requirements concern admission into the human-authored SFT training corpus. They do not cover every possible publication of a dataset, or of software fixtures. Before admission, the team would need at least:

- an agreed, versioned contract and review policy;
- verified licence and consent evidence for every record;
- completed human review, including specialist approval where required;
- confirmed exclusion of all software fixtures;
- an overlap check using a named profile, with its limits reported.

Passing the toolkit audit does not meet these requirements on its own.

[issue-2]: https://github.com/Romanian-AI-Initiative/sft-quality-toolkit/issues/2
[pr3-review]: https://github.com/Romanian-AI-Initiative/sft-quality-toolkit/pull/3#pullrequestreview-6591581729
[toolkit-pr4]: https://github.com/Romanian-AI-Initiative/sft-quality-toolkit/pull/4
[interop]: https://github.com/pax-k/rai/blob/bb4a46da50fee4bb86a25d669f9023842a960107/docs/sft-toolkit-interop.md
[rai-quality]: https://github.com/pax-k/rai/blob/bb4a46da50fee4bb86a25d669f9023842a960107/src/rai/posttrain/quality.py
[rai-text]: https://github.com/pax-k/rai/blob/bb4a46da50fee4bb86a25d669f9023842a960107/src/rai/text.py
[rai-prepare]: https://github.com/pax-k/rai/blob/bb4a46da50fee4bb86a25d669f9023842a960107/src/rai/posttrain/prepare.py#L391-L410
[rai-config]: https://github.com/pax-k/rai/blob/bb4a46da50fee4bb86a25d669f9023842a960107/src/rai/posttrain/config.py#L193-L196
[g4-pr]: https://github.com/Romanian-AI-Initiative/evaluation/pull/11
[g4-review]: https://github.com/Romanian-AI-Initiative/evaluation/pull/11#pullrequestreview-6565131571
[g4-protocol]: https://github.com/Romanian-AI-Initiative/evaluation/blob/0e62acf6424f1587cc96f6a4c4962425f260d514/docs/data-integrity-protocol.md
