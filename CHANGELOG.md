# Changelog

## Unreleased

- `--exclude-hashes FILE`: flag messages containing a paragraph of a published held-out list (rule `heldout-paragraph-v1` of the RAI tokenizer bake-off), as `HELDOUT_PARAGRAPH_MATCH`: an error in the training split, a warning in the evaluation split. The report states the lists used (hash count and SHA-256), the coverage and that matching is exact only.
- Report schema version 3: `heldout_check` and the split counters `heldout_match_records`, `heldout_match_messages`.
- `examples/heldout_hash_vectors.jsonl`: the rule's test vectors, artificial, from the bake-off.

## 0.1.2 — Collaborative preview

Initial community-facing version of the toolkit, following local prototype iterations.

- UTF-8 JSONL and conversation structure validation, with configurable required metadata fields.
- Unicode NFC and Romanian cedilla checks, exact duplicate detection and exact train/eval overlap reporting.
- Report schema version 2, explicit comparison coverage and configurable limits for findings and physical line size.
- CLI exit codes distinguish quality findings from operational failures and internal errors.
- Output alias protection for stdout and stderr after argument parsing. See the README for shell redirection limitations.
- Automated tests and artificial software fixtures for local reproduction.

The input contract is provisional. No claim is made that an audit certifies a dataset as contamination-free or ready for training.
