"""Held-out paragraph matching: rule heldout-paragraph-v1 of the RAI tokenizer bake-off.

The bake-off publishes the SHA-256 of every normalised paragraph of its held-out test corpus
(corpus/heldout_paragraphs.sha256 in Romanian-AI-Initiative/tokenizer-bakeoff; the rule is in its
corpus/HELDOUT_HASHES.md). Applying the same rule to message text and looking the hashes up shows
messages that contain a paragraph of that corpus, without either side holding the other's text.

`normalize` and `_fix_stray_cedillas` follow tokenizer-bakeoff's bakeoff/normalize.py, which takes
them from pax-k/rai (src/rai/text.py), Apache-2.0: they must give the same result byte for byte, or
no hash would match. examples/heldout_hash_vectors.jsonl, copied from the bake-off, checks that.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from pathlib import Path

RULE = "heldout-paragraph-v1"
MIN_CHARS = 40
CEDILLA_TO_COMMA = str.maketrans({"\u015f": "\u0219", "\u015e": "\u0218", "\u0163": "\u021b", "\u0162": "\u021a"})
COMMA_LETTERS = frozenset("\u0219\u0218\u021b\u021a")
_HEX64 = re.compile(rb"[0-9a-f]{64}\n")


def _fix_stray_cedillas(text: str) -> str:
    """Turn a U+0327 that NFC would compose with a preceding ș/ț/Ș/Ț into U+0326 (comma below)."""
    chars = list(text)
    for i, ch in enumerate(chars):
        if ch not in COMMA_LETTERS:
            continue
        for j in range(i + 1, len(chars)):
            c = chars[j]
            if c == "\u0327":
                chars[j] = "\u0326"
                continue
            ccc = unicodedata.combining(c)
            if ccc == 0 or ccc >= 202:
                break
    return "".join(chars)


def normalize(text: str) -> str:
    """NFC, then ş/ţ/Ş/Ţ -> ș/ț/Ș/Ț. Never lowercases, never strips diacritics or collapses white space."""
    out = unicodedata.normalize("NFC", text).translate(CEDILLA_TO_COMMA)
    if "\u0327" in out:
        fixed = _fix_stray_cedillas(out)
        if fixed != out:
            out = unicodedata.normalize("NFC", fixed)
    return out


def paragraph_digests(text: str) -> list[str]:
    """Hex SHA-256 of every normalised line, stripped, of at least MIN_CHARS code points.

    Lines end at LF only. str.strip() removes Unicode White_Space and U+001C-U+001F, as the rule says.
    """
    out = []
    for line in normalize(text).split("\n"):
        p = line.strip()
        if len(p) >= MIN_CHARS:
            out.append(hashlib.sha256(p.encode("utf-8")).hexdigest())
    return out


def load_hash_list(path: Path) -> tuple[frozenset[str], str]:
    """The hashes of a published list, and the list's own SHA-256. Raises ValueError if malformed.

    The format is strict (one lower-case hex digest and LF per line, nothing else), so that a wrong
    file, such as a dataset passed by mistake, is refused rather than matched against nothing.
    """
    data = Path(path).read_bytes()
    hashes = set()
    for n, line in enumerate(data.splitlines(keepends=True), 1):
        if not _HEX64.fullmatch(line):
            raise ValueError(f"line {n} is not a lower-case SHA-256 hex digest followed by LF")
        hashes.add(line[:64].decode("ascii"))
    if not hashes:
        raise ValueError("the list has no hashes")
    return frozenset(hashes), hashlib.sha256(data).hexdigest()
