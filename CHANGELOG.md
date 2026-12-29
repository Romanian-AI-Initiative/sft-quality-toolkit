# Changelog

## 0.1.2 — Collaborative preview

Initial community-facing version of the toolkit, following local prototype iterations.

- UTF-8 JSONL and conversation structure validation, with configurable required metadata fields.
- Unicode NFC and Romanian cedilla checks, exact duplicate detection and exact train/eval overlap reporting.
- Report schema version 2, explicit comparison coverage and configurable limits for findings and physical line size.
- CLI exit codes distinguish quality findings from operational failures and internal errors.
- Output alias protection for stdout and stderr after argument parsing. See the README for shell redirection limitations.
- Automated tests and artificial software fixtures for local reproduction.

The input contract is provisional. No claim is made that an audit certifies a dataset as contamination-free or ready for training.
