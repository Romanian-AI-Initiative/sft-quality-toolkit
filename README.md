# RAI SFT Dataset Quality Toolkit

**Version 0.1.2 · Collaborative preview.** A candidate contribution to the Romanian AI Initiative (RAI). The input contract and quality policy are provisional and open to community review. This is not an adopted RAI dataset standard. Software licensing and contribution terms are pending confirmation.

A small, deterministic, read-only audit of Romanian SFT conversation files. CPU-only, standard library, no network, no runtime dependencies. Intended to assist human reviewers, not replace them.

## Quick start

Requires Python 3.10+. Open a terminal in the repository root (the folder containing `rai_sft_qa/`). No installation is needed.

```sh
python -m rai_sft_qa --version
python -m unittest discover -s tests -v
python -m rai_sft_qa examples/clean_train.jsonl --eval examples/clean_eval.jsonl --require-field provenance
python -m rai_sft_qa examples/audit_train.jsonl --eval examples/audit_eval.jsonl --require-field provenance
```

The second audit intentionally returns exit code 1. All fixtures in `examples/` are artificial **software test fixtures only** and must never be treated as human-authored SFT examples or included in model training or benchmark datasets.

The commands generate JSON reports on standard output. The first audit is expected to return 0 and the second 1.

For your own authorized data, keep inputs in `local_data/` and reports in `local_reports/`; Git ignores both, and the repository ignore rules exclude common dataset and report formats except the explicitly included software fixtures. Ignore rules are not a security boundary: inspect staged files before every commit. **Never redirect to an input path.** With `>` or `2>`, the shell empties the file before Python starts, and no application can prevent that. The tool does refuse to run (exit 2) when its standard output or standard error is an existing input file, including through a hard or symbolic link, which protects the data with `>>` and `2>>`.

- If standard error is an input file, the refusal is **silent**: exit 2 with no message and no report, because a message would be written into the data.
- The check needs the parsed arguments. Output produced before that point is not covered: argument errors (e.g. `--max-line-bytes abc`), `--help`, `--version`, and errors from Python itself while starting. With `2>>` or `>>` onto a data file, these can still append to it.

```sh
mkdir -p local_reports
python -m rai_sft_qa local_data/train.jsonl --eval local_data/eval.jsonl --require-field provenance > local_reports/audit-report.json
```

Use `python3` on systems where `python` is unavailable. `--help` lists CLI options. An optional packaging configuration is supplied; `python -m pip install .` enables the `rai-sft-qa` command. Source invocation requires only the standard library.

## Provisional input contract

UTF-8 JSON Lines: one JSON object per physical line. Each record contains `messages`, a non-empty list of objects with `role` and non-blank string `content`. Roles: optional `system` first, then alternating `user` / `assistant` pairs, ending with `assistant`. Other fields are permitted and ignored except explicitly required metadata fields. Tool calls, multimodal content, preference pairs, and alternative turn structures are out of scope. An evaluation split is optional; when absent the report explicitly indicates that cross-split checks were not run.

```json
{"messages":[{"role":"user","content":"Întrebare fictivă?"},{"role":"assistant","content":"Răspuns fictiv."}],"provenance":"synthetic_software_fixture"}
```

The line above is an artificial test fixture. It is not a training example.

`--messages-key turns` changes the name of the conversation field. Repeat `--require-field NAME` to require top-level fields, e.g. provenance and licence. These checks verify presence and non-emptiness only (not the validity of a licence, authenticity of consent, or origin of the text). Field values `false` and `0` count as present. Metadata names must be non-empty. The role sequence remains fixed in this MVP; further adapters depend on community agreement.

## Quality gates

| Code | Severity | Meaning |
|---|---|---|
| `EMPTY_FILE` | error | No physical lines (line 0 denotes the entire file). |
| `LINE_TOO_LARGE` | error | Physical line longer than `--max-line-bytes`; it was skipped without parsing. |
| `INVALID_UTF8`, `BLANK_LINE`, `INVALID_JSON` | error | Invalid encoding, blank line, or invalid/unsupported JSON (including duplicate object keys, NaN and escaped lone surrogates). |
| `RECORD_NOT_OBJECT`, `MESSAGES_NOT_NONEMPTY_LIST` | error | Record/field structure is incompatible. |
| `MESSAGE_NOT_OBJECT`, `INVALID_ROLE`, `INVALID_CONTENT`, `INVALID_TURN_SEQUENCE` | error | Invalid message structure or conversation sequence. |
| `REQUIRED_FIELD_MISSING` | error | A configured metadata field is missing or empty. |
| `NON_NFC_TEXT` | warning | Content differs from its Unicode NFC form. |
| `ROMANIAN_CEDILLA_VARIANT` | warning | Content contains precomposed Ş/ş/Ţ/ţ. Romanian comma-below variants are Ș/ș/Ț/ț. |
| `EXACT_DUPLICATE` | warning | Same ordered role/content pairs occur earlier in the same split. |
| `TRAIN_EVAL_EXACT_OVERLAP` | error | An evaluation conversation has identical ordered role/content pairs to a training conversation. |
| `HELDOUT_PARAGRAPH_MATCH` | error (train), warning (eval) | With `--exclude-hashes`: a message contains a paragraph of a published held-out list. |

Duplicate identity is based on SHA-256 of serialized ordered `(role, content)` pairs. JSON spacing, object key order, and metadata do not affect identity; conversation text, case, whitespace, and Unicode normalization do. Digests are not written to reports. A repeat references the first matching line. Malformed conversations cannot be compared; structurally valid conversations with missing metadata are still included in overlap detection. This is exact conversation overlap, **not proof that a benchmark is contamination-free**. It misses shared prompts with different responses, conversations that differ only in the system message or by one space, a conversation contained in a longer one, paraphrases, fragments, external pretraining contamination, and normalization-equivalent strings.

## Held-out paragraph lists

`--exclude-hashes FILE` (repeatable) checks every message of the structurally valid conversations against a published list of held-out paragraph hashes, such as the RAI tokenizer bake-off's test corpus ([`corpus/heldout_paragraphs.sha256`](https://github.com/Romanian-AI-Initiative/tokenizer-bakeoff/blob/main/corpus/heldout_paragraphs.sha256)), which must never be used for training. The list holds only hashes; this tool applies the same rule, `heldout-paragraph-v1` ([specification](https://github.com/Romanian-AI-Initiative/tokenizer-bakeoff/blob/main/corpus/HELDOUT_HASHES.md)), to each message: Unicode NFC and cedilla ş/ţ → comma-below ș/ț, split at line feeds, strip, keep lines of at least 40 code points, SHA-256. A match is an error in the training split and a warning in the evaluation split.

```sh
python -m rai_sft_qa local_data/train.jsonl --eval local_data/eval.jsonl --exclude-hashes local_data/heldout_paragraphs.sha256
```

Pin the list: take it from a known commit of its repository and keep the commit with the report, which records each list's hash count and SHA-256 (`heldout_check.lists`). A list must contain only lower-case hex digests, one per line; anything else stops the audit (exit 2). `examples/heldout_hash_vectors.jsonl` holds the rule's published test vectors (artificial fixtures, copied from the bake-off, Apache-2.0); the tests check this implementation against them.

A match means a normalized, exact copy of a held-out paragraph. It misses reworded, shortened or split paragraphs, lines under 40 characters and held-out text joined with other text on one line: **no match is not proof of absence**.

## Limits

- `--max-findings-per-code N` (default 1000, 0 allowed) bounds the detailed findings kept for each code over the whole run, both splits together. The first ones in input order are kept, so findings of the evaluation split may be omitted if the training split used up the limit. Counters, `invalid_records` and the exit code always cover every issue.
- `--max-line-bytes N` (default 16777216, i.e. 16 MiB, line terminator included) rejects longer lines as `LINE_TOO_LARGE` without holding them in memory. v0.1.0 had no such limit: raise it if legitimate records are longer. It bounds the input size of a record, not the memory that its parsed form needs, which can be many times larger.

## Report contract

JSON is written to standard output. Exit codes: `0` no error (warnings allowed), `1` quality errors or warnings with `--fail-on-warning`, `2` argument/input/output error or memory exhaustion (without a message if standard error is an input file), `3` a defect in this tool (a Python traceback is printed; it may quote input, so treat it like the data). A process killed by the system returns the system's own code. No output file is opened by the application; shell redirection is optional. Identical inputs, configuration and compatible runtime/Unicode versions yield deterministic reports. No timestamps, raw conversation content, metadata values, or text fingerprints in report. Line numbers are 1-based; `message_index` is 0-based. Reports may still reveal structural details and should be handled according to data access policy.

- `config`: provisional schema settings and Unicode database version; `cross_split_checked`, which only says that an evaluation file was supplied (see `overlap_check` for coverage).
- `report_version`: 3 with held-out lists (unreleased): adds `heldout_check` and the split counters `heldout_match_records` and `heldout_match_messages`. 2 since v0.1.1. Earlier fields keep their names and meaning, except that `findings` may be truncated since version 2.
- `overlap_check`: what the train/eval comparison covered. `scope` is always `exact_match_only` and `certifies_contamination_free` is always `false`.
  - `status`: `disabled` (no evaluation file), `incomplete` (at least one uncompared record, or a split with nothing comparable) or `complete`. `complete` only means that every record took part in the exact comparison.
  - `train`, `eval`: `null` when disabled; otherwise `records` = physical lines, `comparable` = structurally valid conversations, and `uncompared` = all other lines, blank ones included. `comparable + uncompared = records`. Missing required metadata does not make a record uncompared. If `status` is `incomplete`, fix the reported errors and run the audit again before drawing conclusions about overlap.
- `heldout_check`: what the held-out comparison covered. `rule` is `heldout-paragraph-v1`, `scope` is always `exact_normalized_paragraphs` and `certifies_heldout_free` is always `false`; `lists` gives each list's hash count and SHA-256.
  - `status`: `disabled` (no `--exclude-hashes`), `incomplete` (at least one record was not a structurally valid conversation, so it was not checked) or `complete`.
  - `train`, `eval`: `null` when disabled or when there is no evaluation file; otherwise `records`, `checked` and `unchecked`, like `overlap_check`.
- `findings_retention`: the limit, whether `findings` is truncated, and retained/omitted counts in total and by code.
- `splits`: physical lines, successfully parsed records, structurally valid conversations, invalid records, unique conversation counts, duplicate and overlap counts, message counts by role, character counts and comma/cedilla counts. `invalid_records` counts decoding/JSON/schema/required-field failures before duplicate/overlap checks. It is not the complement of `valid_conversations` because valid conversation shape and metadata validity are distinct. Message and character statistics include repeats and structurally valid conversations with missing metadata. `characters` counts Unicode code points, not bytes, graphemes or tokens.
- `summary`: issue counts (not record counts), by severity and code.
- `findings`: severity, code, split and line, optionally message index, field name, first split and first line. Limited as described above. No automated edits.

Reports are sorted for stable output; findings are emitted in input traversal order. The algorithm streams lines but retains fingerprints and a bounded number of findings; memory is O(unique valid conversations) plus the parsed form of one line. No complete hostile-input security evaluation has been done.

## Explicit non-goals / open decisions

- No detection of AI authorship, factual correctness, linguistic fluency, missing diacritics in general, sensitive data, near duplicates, licence validity or legal consent.
- No automatic rewriting, normalization, dataset splitting, or upload.
- No inference, tokenizer benchmarking, GPU workload or semantic model.
- No guarantee of clean evaluation data; restricted evaluation access and independent peer review remain necessary.
- Confirm the community's schema, role policy, provenance/consent fields, severity policy and private evaluation protocol with G2/G4/G6 before adoption. Keep synthetic fixtures out of any corpus. Do not pass real held-out data or community personal data into public issues, external AI systems or public CI logs.

## Verification

Run the test suite and the two fixture commands above to reproduce the expected behaviour. The clean fixture should have no findings; the deliberately defective fixture should report four errors and three warnings and return exit 1. This demonstrates software behaviour on artificial fixtures, not the quality of any real corpus. Linux is the tested platform; Windows and macOS have not been verified.

## Synthetic integrity pilot

`pilots/` holds a separate reference harness for the draft G4 benchmark integrity protocol. It runs on artificial fixtures only and is not part of the toolkit or its command line. See [docs/synthetic-integrity-pilot.md](docs/synthetic-integrity-pilot.md).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md), the [proposed schema](docs/schema-draft.md) and [ROADMAP.md](ROADMAP.md). All contributors are invited to help define the input contract and review criteria.
