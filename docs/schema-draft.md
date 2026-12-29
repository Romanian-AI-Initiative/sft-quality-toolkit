# SFT input contract — discussion draft

**Status: proposal, not an adopted schema.** The current CLI supports `messages` with `role` and `content` and configurable top-level metadata presence checks. It does not yet implement the metadata contract described below or an instruction/input/output adapter.

## Candidate record

The example is an artificial software illustration, not human-authored training data.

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
  "messages": [
    {"role": "user", "content": "Câte minute are o oră?"},
    {"role": "assistant", "content": "O oră are 60 de minute."}
  ],
  "review_status": "pending",
  "reviews": []
}
```

## Open decisions

| Topic | Question for discussion |
| --- | --- |
| Format | Canonical conversational format or instruction/input/output? Should both be accepted via explicit adapters? |
| Identity | How are stable unique record IDs assigned? |
| Language and domain | Which controlled vocabulary and multilingual exceptions are needed? |
| Provenance and licence | Which source types, consent records and licence identifiers are required? Null or unknown licences must not imply permission to train. |
| Authors and reviewers | Use pseudonymous IDs where possible. Keep identity and consent records separately with controlled access. |
| Creation method | How is human authorship declared and reviewed? Software fixtures must never enter the human-authored pilot. |
| Review | Which statuses and per-reviewer rubric scores should be stored? How are disagreements resolved? |
| Evaluation | Which datasets and versions are compared, and how are private held-out items protected? |

## Separation of responsibilities

The validator can check structure, permitted values, presence of fields and deterministic text properties after the contract is agreed. Human reviewers judge factual correctness, naturalness, relevance, authorship concerns and specialist-domain accuracy. Metadata presence alone does not establish authenticity, consent or legal rights.

The final schema and any adapters should be agreed jointly with G2, G4 and G6 before being enforced. Preserve original text and provenance when converting formats.
