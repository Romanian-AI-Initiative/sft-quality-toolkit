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
| `PERSON_NAME_CANDIDATE` | warning | Only with `--screen person-names`: the message seems to contain a person's name. Offsets and rule ids only; see [Person-name screening](#person-name-screening-experimental-opt-in). |

Duplicate identity is based on SHA-256 of serialized ordered `(role, content)` pairs. JSON spacing, object key order, and metadata do not affect identity; conversation text, case, whitespace, and Unicode normalization do. Digests are not written to reports. A repeat references the first matching line. Malformed conversations cannot be compared; structurally valid conversations with missing metadata are still included in overlap detection. This is exact conversation overlap, **not proof that a benchmark is contamination-free**. It misses shared prompts with different responses, conversations that differ only in the system message or by one space, a conversation contained in a longer one, paraphrases, fragments, external pretraining contamination, and normalization-equivalent strings.

## Limits

- `--max-findings-per-code N` (default 1000, 0 allowed) bounds the detailed findings kept for each code over the whole run, both splits together. The first ones in input order are kept, so findings of the evaluation split may be omitted if the training split used up the limit. Counters, `invalid_records` and the exit code always cover every issue.
- `--max-line-bytes N` (default 16777216, i.e. 16 MiB, line terminator included) rejects longer lines as `LINE_TOO_LARGE` without holding them in memory. v0.1.0 had no such limit: raise it if legitimate records are longer. It bounds the input size of a record, not the memory that its parsed form needs, which can be many times larger.

## Report contract

JSON is written to standard output. Exit codes: `0` no error (warnings allowed), `1` quality errors or warnings with `--fail-on-warning`, `2` argument/input/output error or memory exhaustion (without a message if standard error is an input file), `3` a defect in this tool (a Python traceback is printed; it may quote input, so treat it like the data). A process killed by the system returns the system's own code. No output file is opened by the application; shell redirection is optional. Identical inputs, configuration and compatible runtime/Unicode versions yield deterministic reports. No timestamps, raw conversation content, metadata values, or text fingerprints in report. Line numbers are 1-based; `message_index` is 0-based. Reports may still reveal structural details and should be handled according to data access policy.

- `config`: provisional schema settings and Unicode database version; `screens` (name → profile) only when a screen is enabled; `cross_split_checked`, which only says that an evaluation file was supplied (see `overlap_check` for coverage).
- `report_version`: 2 since v0.1.1. All version 1 fields keep their names and meaning, except that `findings` may now be truncated.
- `overlap_check`: what the train/eval comparison covered. `scope` is always `exact_match_only` and `certifies_contamination_free` is always `false`.
  - `status`: `disabled` (no evaluation file), `incomplete` (at least one uncompared record, or a split with nothing comparable) or `complete`. `complete` only means that every record took part in the exact comparison.
  - `train`, `eval`: `null` when disabled; otherwise `records` = physical lines, `comparable` = structurally valid conversations, and `uncompared` = all other lines, blank ones included. `comparable + uncompared = records`. Missing required metadata does not make a record uncompared. If `status` is `incomplete`, fix the reported errors and run the audit again before drawing conclusions about overlap.
- `findings_retention`: the limit, whether `findings` is truncated, and retained/omitted counts in total and by code.
- `splits`: physical lines, successfully parsed records, structurally valid conversations, invalid records, unique conversation counts, duplicate and overlap counts, message counts by role, character counts and comma/cedilla counts, and `person_name_screened_messages` / `person_name_messages` / `person_name_spans` only when the person-name screen is enabled. `invalid_records` counts decoding/JSON/schema/required-field failures before duplicate/overlap checks. It is not the complement of `valid_conversations` because valid conversation shape and metadata validity are distinct. Message and character statistics include repeats and structurally valid conversations with missing metadata. `characters` counts Unicode code points, not bytes, graphemes or tokens.
- `summary`: issue counts (not record counts), by severity and code.
- `findings`: severity, code, split and line, optionally message index, field name, first split and first line, and for `PERSON_NAME_CANDIDATE` `span_count`, up to five `spans` and `spans_truncated` (true when `span_count` is larger than the list). Limited as described above. No automated edits.

Reports are sorted for stable output; findings are emitted in input traversal order. The algorithm streams lines but retains fingerprints and a bounded number of findings; memory is O(unique valid conversations) plus the parsed form of one line, plus, with `--screen person-names`, up to about 140 MiB to screen one message (see the screening section). No complete hostile-input security evaluation has been done.

## Person-name screening (experimental, opt-in)

Structured identifiers such as CNP, IBAN, phone numbers and e-mail addresses have fixed formats and are easy to match; person names do not. This screen reports **where** a message seems to contain a person's name, so that a reviewer can look at it. It never masks, rewrites or removes text; masking remains the pipeline's job.

```sh
python -m rai_sft_qa local_data/train.jsonl --screen person-names > local_reports/audit-report.json
```

Without `--screen` the report is exactly as before. With it, every message that passes the role and content checks is screened, in any record whose messages field is a non-empty list, whatever the record's other checks find (turn order, a sibling message with an invalid role, missing metadata). Not screened: lines rejected before the message checks (invalid UTF-8 or JSON, a record that is not an object, a missing or empty messages list), messages that are not objects or have an invalid role or content, messages longer than 1,000,000 characters (counted as `person_name_unscreened_messages`), and every field outside the messages. Each message with candidates gets one `PERSON_NAME_CANDIDATE` warning with `span_count`, up to five `spans`, each `{start, end, rule}`, and `spans_truncated`, true when some spans were left out of the list. Offsets are Python string (code point) indices into the message content, end-exclusive. The report never contains the matched text or the words around it. `config.screens` records the profile (`{"person-names": "ro-person-v1"}`), and each split gains `person_name_screened_messages` (messages screened), `person_name_unscreened_messages` (messages that passed the checks but were too long to screen), `person_name_messages` (messages with at least one candidate) and `person_name_spans`. The report shows where candidates are, so a report on real data is itself sensitive.

The screen recognises mentions of person names, a linguistic category; it does not decide what is personal data. Names inside the name of a company (`Ion Popescu SRL`), street or institution are not reported. Names of a PFA or an individual enterprise (`Ion Popescu PFA`, `Popescu Ion Întreprindere Individuală`) and of a legal representative or administrator are reported, because they name the person. Whether a mention is personal data, and what to do with it, is decided by the reviewer or the pipeline. A candidate is not proof of personal data, and no candidates is not proof that there is none. Treat the warning as a request for human review. Like any warning, it makes the exit code `1` only with `--fail-on-warning`.

**Profile `ro-person-v1`** (`rai_sft_qa/screening.py`) is deterministic and rule-based, with no model and no network. It uses:

- a self-authored lexicon of 245 common Romanian given names (with standard diminutives) and 113 common surnames (`Pârvu` and `Pîrvu` are both listed: the two spellings fold differently). Surnames ending in `-escu`, `-eanu`, `-ianu`, `-ache` or `-oiu` are left out of the list, because a suffix rule recognises them;
- context cues: titles and their abbreviations (`dl.`, `dna.`, `dr.`, `prof.`, `domnule`, …), office nouns (`Ministrul`, `Primarul`, `Director`, `Profesor`, …), kinship and role nouns (`fratele`, `colega`, `familia`, …), and the genitive article `lui`;
- blockers for place, street, institution and organisation names (`strada`, `Colegiul`, `Sf.`, a trailing `SRL`, …), and their genitive forms. Street, place and school forms block in any case (`capătul străzii Mihai Eminescu`, `Școlii`). The others block only when capitalised, in capitals, or before quotes or a capitalised descriptor (`Spitalului Ion Popescu`, `spitalului „Ion Popescu”`), because in lower case they often end a phrase before a name (`administratorul firmei Ion Popescu`). In these, a person's name is not a mention of that person.

Inflected forms are matched through a small set of candidate base forms (`Mariei` → `maria`, `Popescului` → `popescu`, `Radule` → `radu`). The vocative `-le` counts only for a base that does not end in `-a`, so `Sandale` and `Anale` are not read as `Sanda` and `Ana`. Lexicon and suffix lookup is insensitive to case, diacritics and the cedilla/comma-below variants, and to decomposed (NFD) text, but a name must start with a capital letter. Letters, case and diacritic folding come from explicit tables for the Latin ranges, not from the Python Unicode database, so the same text gives the same spans on every supported Python version.

Rule ids are `ro-person-v1/<rule>`:

| Rule | Meaning |
|---|---|
| `title-cue` | A title or honorific followed by up to three capitalised words. After `conf.` or an abbreviation in capitals without its period (`DNA`, `DR`), one of those words must be a lexicon name or a suffixed surname; after an office noun, the first word must be one. |
| `kin-cue` | A kinship or role noun followed by up to three capitalised words. |
| `genitive-cue` | `lui` followed by a lexicon name or a suffixed surname. |
| `initial-surname` | One to three initials followed by a surname. |
| `given-surname` | A lexicon given name followed by a capitalised surname-like word. |
| `surname-pair` | Two capitalised words, one with a surname suffix (or a lexicon surname next to a lexicon given name). |
| `given-name` | A lexicon given name on its own, unless it is also a common word, a month or a town name (`Victoria`, `August`, `Doina`, `Roman`, …), or the last word of a multi-word proper name inside a sentence (`la Alba Iulia`, `cu Buzdugan Ilinca`). |

**Measured on the labelled test set** `tests/fixtures/ro_person_names_v1.jsonl` (50 artificial sentences: 32 with 36 names and 18 traps; 14 of the 36 names are outside the lexicon):

| Measure | Result |
|---|---|
| Exact-span precision / recall | 36/36 = 1.00 / 36/36 = 1.00 |
| Overlap recall | 36/36 |
| Recall on names outside the lexicon | 14/14 |
| Negative sentences with any span | 0/18 |

The tests fail if exact precision or recall drops below 0.9, overlap recall below 0.95, out-of-lexicon recall below 0.75, or if more than two negative sentences get a span; the predicted spans are also pinned by digest, so any change in behaviour is visible in review. These numbers describe the screen on sentences written by the same author as the rules, so they are an upper bound.

**Independent challenge set.** Another contributor wrote a 40-sentence set (24 sentences with 25 names, 16 traps; AI-assisted annotation, reviewed by one Romanian speaker) and ran it on commit `f3bbe69`: exact-span precision 16/19 = 0.84, recall 16/25 = 0.64 (95% interval about 0.45–0.80), 2 of 16 negative sentences with a span. The set is not part of this repository. The changes made after that commit address other cases found in the same review and leave these numbers unchanged. The set is small and deliberately hard, and neither set measures performance on real SFT data. Once the rules are adjusted to it, it becomes a development set, and the next independent measurement needs a new unseen set.

**Known limitations.**

- A surname without a recognised suffix is missed after `lui` or next to an ambiguous or out-of-lexicon given name (`lui Obreja`, `Vintilă Obreja`, `Ion Vârlan`). Surname-first pairs without a suffix are missed too, and so is a genitive surname next to an out-of-lexicon word (`Vasilescului Brumaru`): a suffix found only after removing `-lui` does not make a pair, because many common nouns end that way (`Războiului Rece`).
- Names written entirely in capitals are found only through the lexicon, a suffix or a cue, and a cue alone carries only the first word after it (`DR. ANA VÂRLAN` → `ANA`).
- After a weak cue, a surname that is neither listed nor suffixed is missed (`Conf. Vârlan`, `DR Vârlan`, `DL VINTILĂ`, `Doamna Doctor Vârlan`).
- Lower-case and mixed-case names are not reported (`radu morărescu`, `iULIA Dobre`).
- A surname on its own is not reported (`Popescu a semnat`, `cu Ionescu`), and initials need a listed or suffixed surname after them (`R. M. Sârbu` is missed).
- At the start of a sentence or after a colon, `Alba Iulia` gives `Iulia`.
- Given names that are also common words are not reported on their own (`Marin a venit`).
- Names of three or more words may be cut to two (`Ion Luca Caragiale` → `Ion Luca`).
- Some foreign words end like Romanian surnames (`Apache Kafka`, `Apache Spark`).
- A capital letter with a period before a name reads as an initial (`vitamina C. Radu` → `C. Radu`).
- A title abbreviation that really ends a sentence makes the next capitalised word a candidate (`la dr. Rețeta e scumpă` → `Rețeta`), and `Dr. Taberei` reads as a title.
- A street, place or school genitive before a person's name hides it (`La poarta liceului Andrei Popa aștepta` → none).
- A blocker further than one word before the name does not apply (`Școala Nr. 5 Mihai Eminescu`, `Strada lui Ion Popescu`). Lower-case `șos.` is not treated as an abbreviation, and a capital `SF.` in mixed-case text blocks only before a word in capitals (`De SF. Andrei` → `Andrei`). In capitals, `SF.` and `SOS.` always block the next name.
- In all-caps text a company marker counts only right after the name (`ION POPESCU CONSTRUCT SRL` → `ION POPESCU`).
- Dotted company markers (`S.R.L.`) are not recognised.
- When several rules cover the same words, the lowest-numbered rule in the table above is reported.
- Memory: screening one message needs up to about 140 bytes per character (measured on text of one-letter words; ordinary prose needs about 80). Without a limit, one 16 MiB line could need over 2 GiB, so the audit screens messages of up to 1,000,000 characters (about 140 MiB) and counts longer ones as `person_name_unscreened_messages` instead. `screen()` called directly has no such limit. Screening in bounded windows with identical results would remove the cap; it is not done yet.

**Test set format and versioning.** One JSON object per line with exactly `id`, `text`, `spans` (`start`, `end`, `label` = `PERSON`, `surface`, `in_lexicon`), `category` and `note`. Every sentence and every name is invented. The file is an artificial software test fixture, like those in `examples/`: it must never be used as training or benchmark data.

Annotation rules:

- A span covers the name only: no titles, no `lui`, no punctuation. Initials keep their period.
- Contiguous given names and surnames form one span.
- Inflected forms are kept as written.
- In `familia X`, the span is `X`.
- Names inside place, street, institution and organisation names are not spans.

The set is frozen. Its SHA-256, over LF line endings, is `1240de636311472eb5a5a5c6b0f422a2066a8cbb84004e40f38557cc0702fc68` and is checked by the tests. A change makes a new version (`ro_person_names_v2.jsonl`). Once released, a change to the screen's rules makes a new profile name, so that results stay comparable within one name.

Categories:

- positive: `full-name`, `given-cue`, `title-cue`, `genitive-dative`, `vocative`, `hyphenated`, `initials`, `no-diacritics`, `cedilla`, `all-caps`, `multiple-names`, `nfd`, `diminutive`, `family`;
- negative: `place`, `street-institution`, `organisation`, `common-word`, `sentence-initial`, `holiday-month`.

## Explicit non-goals / open decisions

- No detection of AI authorship, factual correctness, linguistic fluency, missing diacritics in general, sensitive data (apart from the opt-in person-name screen, which only points to candidates), near duplicates, licence validity or legal consent.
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
