# Technical design

## Goal

Complement the proposed human-authored SFT guide and peer-review rubric with low-cost technical checks. The initial implementation provides a shared starting point for community review.

## Pipeline

1. Read each UTF-8 JSONL line, up to a configurable size, without modification; reject invalid JSON/duplicate keys.
2. Validate the provisional conversation schema and optional required fields.
3. Flag known Unicode issues without rewriting content.
4. Index SHA-256 conversation identities and report repeated conversations and exact train/eval overlap, together with how many records could not be compared.
5. Produce complete aggregate statistics and a bounded list of location-based JSON findings. Human reviewers decide how to address findings and whether records are eligible for the corpus.

## Acceptance criteria

- Valid input produces exit 0 and zero findings; malformed input gives a nonzero exit and located findings.
- Exact train/eval overlap is an error; repeated examples within one split are warnings.
- Unicode warnings distinguish NFC and precomposed cedilla variants; no claim to automatically restore diacritics.
- The audit reads input data without modifying it. JSON reports omit raw text and metadata values; CLI diagnostics can contain sensitive details. Shell redirection limits are documented in the README.
- The report itself states that matching is exact only, that it does not certify contamination-free evaluation, and whether comparison was disabled, incomplete or complete.
- Truncating findings changes neither counters nor the exit code.
- Held-out lists, when given, are checked with the publisher's exact rule (its test vectors pass); the report states the lists, the coverage and that matching is exact only. No paragraph digest is written to the report.
- Same inputs/config/runtime produce the same report. No network or runtime dependencies.
- Automated tests cover normal and failure paths, including CLI exit codes.

## Design choices

- **Coverage counts physical lines.** A rejected line, even a blank one, makes the comparison `incomplete`. This is deliberately strict: the tool cannot know what a rejected line should have contained. Every uncompared line is also counted as an error.
- **A split with nothing comparable is never `complete`**, so an empty file cannot look like a passed check.
- **One limit per code, for the whole run.** Simple and predictable; a limit per split can be added if omitted evaluation findings prove to be a problem.
- **One resource limit per record, its byte length.** It is checked before decoding. Separate limits for message count or nesting were not added: findings are already bounded and excessive nesting is reported as `INVALID_JSON`.
- **Exit 3 for defects in the tool.** Only expected failures are caught as exit 2; anything else keeps its traceback and can no longer be mistaken for a quality result (exit 1).

## Output safety

- **Neither output stream may be an input file.** Both are checked right after argument parsing, before anything is read or written, and an unusable path does not stop the check of the others. When standard error is the input, the tool stays silent rather than explain itself on standard output, which is reserved for the JSON report.

## Integration boundary

G2: schema, QA and source metadata. G4: independent exact overlap policy, evaluation isolation and reporting. G6: author/reviewer rules, licence/consent, and linguistic criteria. Roles and deliverables are provisional, not assigned by this document. The toolkit does not determine whether content is human-authored or legally reusable.

## Candidate next increment (only after feedback)

Agree input contract and quality gates; review existing tools (e.g. dataset validation and deduplication) before extending this prototype. Consider normalization-aware and prompt-level overlap, near-duplicate candidates, and PII screening only with explicit false-positive handling, safe handling of reports and appropriate access rights. Select one improvement rather than all at once.
