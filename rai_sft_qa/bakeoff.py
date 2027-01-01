"""Read-only overlap checks against the Tokenizer Bake-off published hash format."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path

from .audit import (
    AuditConfigError,
    _bounded_lines,
    _has_surrogate,
    _reject_constant,
    _unique_object,
)

PARAGRAPH_MIN_CHARS = 40
HEX_DIGEST = re.compile(r"[0-9a-f]{64}")
CEDILLA_TO_COMMA = str.maketrans("ŞşŢţ", "ȘșȚț")


def normalize(text: str) -> str:
    """Apply the Bake-off NFC and Romanian cedilla profile to a complete message."""
    text = unicodedata.normalize("NFC", text).translate(CEDILLA_TO_COMMA)
    if "\u0327" not in text:
        return text
    # NFC can reintroduce a cedilla letter when stacked marks remain after translation.
    chars = []
    can_compose_cedilla = False
    for char in text:
        if can_compose_cedilla and char == "\u0327":
            char = "\u0326"
        elif not 0 < unicodedata.combining(char) < 202:
            can_compose_cedilla = char in "ȘșȚț"
        chars.append(char)
    return unicodedata.normalize("NFC", "".join(chars))


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class BakeoffIndex:
    def __init__(self, manifest: Path, paragraphs: Path, max_line_bytes: int):
        self.raw: dict[str, list[str]] = defaultdict(list)
        self.normalized: dict[str, list[str]] = defaultdict(list)
        self.paragraphs: set[str] = set()
        manifest_digest = hashlib.sha256()
        paragraph_digest = hashlib.sha256()
        ids: set[str] = set()
        with manifest.open("rb") as source:
            for number, line in enumerate(_bounded_lines(source, max_line_bytes), 1):
                if line is None:
                    raise AuditConfigError(f"Bake-off manifest line {number}: exceeds line limit.")
                manifest_digest.update(line)
                try:
                    record = json.loads(line.decode("utf-8"), object_pairs_hook=_unique_object,
                                        parse_constant=_reject_constant)
                    doc_id = record["id"]
                    raw, normalized = record["sha256"], record["sha256_normalised"]
                    if (not isinstance(doc_id, str) or not doc_id.strip() or _has_surrogate(record)
                            or doc_id in ids or not HEX_DIGEST.fullmatch(raw)
                            or not HEX_DIGEST.fullmatch(normalized)):
                        raise ValueError
                except (KeyError, TypeError, ValueError, RecursionError):
                    raise AuditConfigError(f"Bake-off manifest line {number}: invalid record, digest or duplicate ID.") from None
                ids.add(doc_id)
                self.raw[raw].append(doc_id)
                self.normalized[normalized].append(doc_id)
        with paragraphs.open("rb") as source:
            for number, line in enumerate(_bounded_lines(source, max_line_bytes), 1):
                if line is None:
                    raise AuditConfigError(f"Bake-off paragraph hash line {number}: exceeds line limit.")
                paragraph_digest.update(line)
                try:
                    digest = line.decode("ascii").removesuffix("\n").removesuffix("\r")
                except UnicodeDecodeError:
                    digest = ""
                if not HEX_DIGEST.fullmatch(digest) or digest in self.paragraphs:
                    raise AuditConfigError(f"Bake-off paragraph hash line {number}: invalid or duplicate digest.")
                self.paragraphs.add(digest)
        if not ids or not self.paragraphs:
            raise AuditConfigError("Bake-off manifest and paragraph hash list must both be nonempty.")
        self.artifacts = {
            "manifest": {"sha256": manifest_digest.hexdigest(), "documents": len(ids)},
            "paragraph_hashes": {"sha256": paragraph_digest.hexdigest(), "unique_hashes": len(self.paragraphs)},
        }

    def matches(self, text: str, counts: dict[str, int]) -> Iterator[tuple[str, dict[str, str | int]]]:
        counts["messages_compared"] += 1
        normalized = normalize(text)
        for doc_id in self.raw.get(_digest(text), ()):
            yield "BAKEOFF_EXACT_DOCUMENT_OVERLAP", {"document_id": doc_id}
        for doc_id in self.normalized.get(_digest(normalized), ()):
            yield "BAKEOFF_NORMALIZED_DOCUMENT_OVERLAP", {"document_id": doc_id}
        for index, line in enumerate(normalized.split("\n")):
            paragraph = line.strip()
            if len(paragraph) >= PARAGRAPH_MIN_CHARS:
                counts["paragraphs_compared"] += 1
                if _digest(paragraph) in self.paragraphs:
                    yield "BAKEOFF_NORMALIZED_PARAGRAPH_OVERLAP", {"paragraph_index": index}
