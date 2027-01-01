# Tokenizer Bake-off adapter verification

The adapter was verified on macOS with Python 3.12.12, Unicode 15.0.0 and SFT Quality Toolkit 0.1.2. The format baseline is Tokenizer Bake-off commit `592ff0858b4c0e00f43bbc6bff666f1252bad6675407b533cfdb9a83b8742b4a` ([PR #4](https://github.com/Romanian-AI-Initiative/tokenizer-bakeoff/pull/4)). The manifest, paragraph list and normalizer are byte-identical to their versions in the parent commit. This verification covers the hash overlap component of [evaluation issue #3](https://github.com/Romanian-AI-Initiative/evaluation/issues/3).

## Synthetic controls

Run from the toolkit checkout. The tests generate their inputs in temporary directories and call the native CLI. They work offline with the Python standard library.

```sh
python3.12 -B -m unittest discover -s tests -v
```

| Input | Exit | Verified findings |
|---|---:|---|
| Clean | 0 | No findings |
| Exact duplicate | 1 | Exact document, normalized document and normalized paragraph |
| Normalization-only duplicate | 1 | Normalized document and normalized paragraph, plus the expected Unicode warnings |
| Malformed paragraph digest | 2 | Diagnostic on stderr and empty stdout |
| Exact duplicate with retention limit 0 | 1 | Three errors counted, zero retained findings |

Observed suite result: 54 tests, 53 passed, one skipped because macOS lacks `/dev/full`. Additional assertions cover the 40-character paragraph threshold, CRLF and partial training coverage, paired artifact arguments, and append redirection to artifact files.

## Published artifact check

Use an existing local Bake-off checkout containing the pinned revision. These commands extract the two published artifacts into a temporary directory, verify their bytes and audit the toolkit's artificial clean fixture. The input files are read-only to the CLI.

```sh
(
  set -eu
  bakeoff_checkout=../tokenizer-bakeoff
  revision=592ff0858b4c0e00f43bbc6bff666f1252bad6675407b533cfdb9a83b8742b4a
  artifacts=$(mktemp -d)
  trap 'rm -rf "$artifacts"' EXIT
  git -C "$bakeoff_checkout" show "$revision:corpus/manifest.jsonl" > "$artifacts/manifest.jsonl"
  git -C "$bakeoff_checkout" show "$revision:corpus/heldout_paragraphs.sha256" > "$artifacts/heldout_paragraphs.sha256"
  (
    cd "$artifacts"
    shasum -a 256 -c <<'CHECKSUMS'
cf655fd4830dabd4e4cd78247cc2417f6e5eb64cfd85058765be5bb12f6d7997  manifest.jsonl
5048f492a1e99e9ec8b4de021e6930d533036794bb2724a0928496ff93cb34d2  heldout_paragraphs.sha256
CHECKSUMS
  )
  python3.12 -B -m rai_sft_qa examples/clean_train.jsonl \
    --bakeoff-manifest "$artifacts/manifest.jsonl" \
    --bakeoff-paragraph-hashes "$artifacts/heldout_paragraphs.sha256"
)
```

Expected exit 0. In report schema 2, `bakeoff_overlap_check.status` is `complete`, `train.matched_records` is 0, and the index reports 3,806 documents and 51,687 unique paragraph hashes. These results cover the supplied synthetic training input and the published hash lists. A contamination assessment and the wider evaluation protocol are outside this run's scope.

## Normalization compatibility

With the same local Bake-off checkout, compare the adapter against the pinned normalizer on 14,443 combinations of Romanian bases and stacked Unicode marks.

```sh
python3.12 -B - <<'PY'
from itertools import product
from subprocess import check_output

from rai_sft_qa.bakeoff import normalize

source = check_output(["git", "-C", "../tokenizer-bakeoff", "show",
    "592ff0858b4c0e00f43bbc6bff666f1252bad6675407b533cfdb9a83b8742b4a:bakeoff/normalize.py"])
upstream = {}
exec(compile(source, "bakeoff/normalize.py", "exec"), upstream)
count = 0
for base in "SsTtŞşŢţȘșȚțا":
    for size in range(4):
        for marks in product("\u0326\u0327\u0301\u031b\u0338\u093c\u0328\u034f\u0300\u0323", repeat=size):
            candidate = f"É {base}{''.join(marks)}\r\n z"
            assert normalize(candidate) == upstream["normalize"](candidate), repr(candidate)
            count += 1
assert count == 14443
print(f"{count} normalization comparisons matched")
PY
```
