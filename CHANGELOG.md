# Changelog

## Unreleased

- Opt-in Romanian person-name screening: `--screen person-names` (profile `ro-person-v1`) reports `PERSON_NAME_CANDIDATE` warnings with offsets and rule ids only, never the matched text. Reports without the option are unchanged. Each split counts the messages screened, those with candidates and those too long to screen (over 1,000,000 characters); each warning says whether its span list was cut.
- Labelled artificial test set `tests/fixtures/ro_person_names_v1.jsonl` (50 sentences) with tests for its format, the screen's measured precision and recall, and report leakage.

## 0.1.2 — Collaborative preview

Initial community-facing version of the toolkit, following local prototype iterations.

- UTF-8 JSONL and conversation structure validation, with configurable required metadata fields.
- Unicode NFC and Romanian cedilla checks, exact duplicate detection and exact train/eval overlap reporting.
- Report schema version 2, explicit comparison coverage and configurable limits for findings and physical line size.
- CLI exit codes distinguish quality findings from operational failures and internal errors.
- Output alias protection for stdout and stderr after argument parsing. See the README for shell redirection limitations.
- Automated tests and artificial software fixtures for local reproduction.

The input contract is provisional. No claim is made that an audit certifies a dataset as contamination-free or ready for training.
