# Roadmap

All items below are proposals for discussion, not assigned tasks or delivery commitments.

## Current preview (0.1.2)

Local CPU-only structural auditing, configurable metadata presence checks, Unicode warnings, exact duplicate and overlap checks, bounded JSON reporting and artificial test fixtures.

## First collaborative milestone

- Agree the SFT input schema and metadata contract with dataset authors and reviewers.
- Separate automated findings from human review decisions and define acceptance criteria.
- Align Romanian normalization and provenance conventions with existing data infrastructure.
- Demonstrate a clean and a deliberately defective artificial fixture.

## Candidate extensions

- Explicit, non-destructive normalization and normalized/prompt-level overlap checks.
- Romanian personal-data screening (CNP, IBAN, telephone and email), with masked findings and measured false positives.
- Evaluate existing near-duplicate tools, including MinHash, before selecting an approach for short conversations.
- Coordinate a versioned, access-controlled benchmark comparison interface with G4.
- Define human reviewer agreement metrics once the rubric and rating scale are agreed.

Prioritize the shared schema first. All subsequent implementation depends on community feedback, available effort and appropriate data access.
