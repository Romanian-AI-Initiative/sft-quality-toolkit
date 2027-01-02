"""Deterministic, content-minimizing audit for a provisional chat schema."""
from __future__ import annotations

import hashlib
import json
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any, BinaryIO, Iterator

from . import __version__
from .heldout import RULE as HELDOUT_RULE
from .heldout import load_hash_list, paragraph_digests

RO_CEDILLA = frozenset("ŞşŢţ")
RO_COMMA = frozenset("ȘșȚț")
MAX_FINDINGS_PER_CODE = 1000
MAX_LINE_BYTES = 16 * 1024 * 1024
OVERLAP_NOTICE = ("Only structurally valid conversations with identical ordered role/content pairs are matched. "
                  "Absence of exact overlap does not certify contamination-free evaluation.")
HELDOUT_NOTICE = ("Only paragraphs that are exact copies of a held-out paragraph after the rule's normalization match. "
                  "Absence of matches does not prove that no held-out text is present.")
HELDOUT_SEVERITY = {"train": "error", "eval": "warning"}


class AuditConfigError(ValueError):
    """The requested audit configuration cannot be used."""


class StrictJSONError(ValueError):
    pass


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise StrictJSONError("duplicate key")
        obj[key] = value
    return obj


def _reject_constant(_value: str) -> None:
    raise StrictJSONError("non-standard JSON constant")


def _has_surrogate(value: Any) -> bool:
    # Python's JSON parser permits escaped lone surrogates, which are not Unicode scalars.
    if isinstance(value, str):
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:  # raised for surrogates only
            return True
        return False
    if isinstance(value, list):
        return any(_has_surrogate(x) for x in value)
    if isinstance(value, dict):
        return any(_has_surrogate(k) or _has_surrogate(v) for k, v in value.items())
    return False


def _fingerprint(messages: list[tuple[str, str]]) -> bytes:
    encoded = json.dumps(messages, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).digest()


def _bounded_lines(source: BinaryIO, limit: int) -> Iterator[bytes | None]:
    """Yield each physical line, or None for one over the limit, without holding it in memory."""
    while raw := source.readline(limit + 1):
        if len(raw) <= limit:
            yield raw
            continue
        while raw and not raw.endswith(b"\n"):
            raw = source.readline(65536)
        yield None


def _nonempty(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, dict)):
        return bool(value)
    return True


def audit(train: Path, evaluation: Path | None = None, *, messages_key: str = "messages",
          required_fields: tuple[str, ...] = (), max_findings_per_code: int = MAX_FINDINGS_PER_CODE,
          max_line_bytes: int = MAX_LINE_BYTES, exclude_hashes: tuple[Path, ...] = ()) -> dict[str, Any]:
    """Audit explicit input splits, without changing, echoing or persisting their content.

    Conversation identity means exact equality of ordered role/content pairs, not raw JSON
    bytes. Metadata is ignored for identity. SHA-256 digests are internal only. Limits bound
    the retained findings and the size of one line; counters always cover every issue.

    `exclude_hashes` are published held-out paragraph lists (rule heldout-paragraph-v1, e.g. the
    tokenizer bake-off's heldout_paragraphs.sha256): a message containing a listed paragraph is
    an error in the training split and a warning in the evaluation split.
    """
    train = Path(train)
    evaluation = Path(evaluation) if evaluation is not None else None
    if evaluation is not None and train.samefile(evaluation):
        raise AuditConfigError("Training and evaluation must be different files.")
    if not messages_key.strip() or any(not f.strip() for f in required_fields):
        raise AuditConfigError("Field names must not be empty.")
    if max_findings_per_code < 0 or not 1 <= max_line_bytes < sys.maxsize:
        raise AuditConfigError("Findings limit must be at least 0 and line limit between 1 and the platform maximum.")
    required_fields = tuple(sorted(set(required_fields)))
    heldout: set[str] = set()
    hash_lists: list[dict[str, Any]] = []
    for hash_path in exclude_hashes:
        try:
            hashes, digest = load_hash_list(Path(hash_path))
        except ValueError as exc:
            raise AuditConfigError(f"Held-out hash list {hash_path}: {exc}.") from None
        heldout |= hashes
        hash_lists.append({"hashes": len(hashes), "sha256": digest})
    findings: list[dict[str, Any]] = []
    by_code: Counter[str] = Counter()
    severities: Counter[str] = Counter()
    stats: dict[str, Any] = {}
    first_train: dict[bytes, int] = {}

    def flag(split: str, line: int, code: str, severity: str, *, message_index: int | None = None,
             first_line: int | None = None, first_split: str | None = None,
             field: str | None = None) -> None:
        by_code[code] += 1
        severities[severity] += 1
        if by_code[code] > max_findings_per_code:
            return
        item = {"split": split, "line": line, "code": code, "severity": severity}
        if message_index is not None:
            item["message_index"] = message_index
        if first_line is not None:
            item["first_line"] = first_line
            item["first_split"] = first_split
        if field is not None:
            item["field"] = field
        findings.append(item)

    inputs = [("train", train)]
    if evaluation is not None:
        inputs.append(("eval", evaluation))
    for split, path in inputs:
        counts = Counter({k: 0 for k in ("lines", "parsed_records", "valid_conversations", "invalid_records",
                                        "unique_conversations", "duplicate_records", "train_overlap_records",
                                        "heldout_match_records", "heldout_match_messages", "messages", "characters", "romanian_comma_chars", "romanian_cedilla_chars")})
        roles: Counter[str] = Counter()
        seen: dict[bytes, int] = {}
        with path.open("rb") as source:
            handle = _bounded_lines(source, max_line_bytes)
            for line_no, raw in enumerate(handle, 1):
                counts["lines"] += 1
                errors_before = severities["error"]
                def issue(code: str, severity: str = "error", **kwargs: Any) -> None:
                    flag(split, line_no, code, severity, **kwargs)

                if raw is None:
                    issue("LINE_TOO_LARGE")
                    counts["invalid_records"] += 1
                    continue
                try:
                    line = raw.decode("utf-8", errors="strict")
                except UnicodeDecodeError:
                    issue("INVALID_UTF8")
                    counts["invalid_records"] += 1
                    continue
                if not line.strip():
                    issue("BLANK_LINE")
                    counts["invalid_records"] += 1
                    continue
                try:
                    record = json.loads(line, object_pairs_hook=_unique_object, parse_constant=_reject_constant)
                    if _has_surrogate(record):
                        raise StrictJSONError("non-scalar Unicode")
                except (ValueError, RecursionError):
                    issue("INVALID_JSON")
                    counts["invalid_records"] += 1
                    continue
                counts["parsed_records"] += 1
                if not isinstance(record, dict):
                    issue("RECORD_NOT_OBJECT")
                    counts["invalid_records"] += 1
                    continue
                for field in required_fields:
                    if field not in record or not _nonempty(record[field]):
                        issue("REQUIRED_FIELD_MISSING", field=field)
                msgs = record.get(messages_key)
                if not isinstance(msgs, list) or not msgs:
                    issue("MESSAGES_NOT_NONEMPTY_LIST")
                    counts["invalid_records"] += 1
                    continue
                pairs: list[tuple[str, str]] = []
                shape_ok = True
                for i, msg in enumerate(msgs):
                    if not isinstance(msg, dict):
                        issue("MESSAGE_NOT_OBJECT", message_index=i)
                        shape_ok = False
                        continue
                    role, content = msg.get("role"), msg.get("content")
                    role_ok = isinstance(role, str) and role in ("system", "user", "assistant")
                    text_ok = isinstance(content, str) and bool(content.strip())
                    if not role_ok:
                        issue("INVALID_ROLE", message_index=i)
                        shape_ok = False
                    if not text_ok:
                        issue("INVALID_CONTENT", message_index=i)
                        shape_ok = False
                    if not (role_ok and text_ok):
                        continue
                    pairs.append((role, content))
                    if unicodedata.normalize("NFC", content) != content:
                        issue("NON_NFC_TEXT", "warning", message_index=i)
                    if any(c in content for c in RO_CEDILLA):
                        issue("ROMANIAN_CEDILLA_VARIANT", "warning", message_index=i)
                if shape_ok:
                    sequence = [r for r, _ in pairs]
                    turns = sequence[1:] if sequence[0] == "system" else sequence
                    if not turns or len(turns) % 2 or any(r != ("user" if i % 2 == 0 else "assistant") for i, r in enumerate(turns)):
                        issue("INVALID_TURN_SEQUENCE")
                        shape_ok = False
                if severities["error"] > errors_before:
                    counts["invalid_records"] += 1
                if not shape_ok:
                    continue
                # Even a record with missing metadata can leak into an evaluation split.
                counts["valid_conversations"] += 1
                for role, content in pairs:
                    roles[role] += 1
                    counts["messages"] += 1
                    counts["characters"] += len(content)
                    counts["romanian_comma_chars"] += sum(map(content.count, RO_COMMA))
                    counts["romanian_cedilla_chars"] += sum(map(content.count, RO_CEDILLA))
                if heldout:
                    matched = [i for i, (_, content) in enumerate(pairs)
                               if any(d in heldout for d in paragraph_digests(content))]
                    counts["heldout_match_messages"] += len(matched)
                    counts["heldout_match_records"] += bool(matched)
                    for i in matched:
                        issue("HELDOUT_PARAGRAPH_MATCH", HELDOUT_SEVERITY[split], message_index=i)
                key = _fingerprint(pairs)
                if key in seen:
                    counts["duplicate_records"] += 1
                    issue("EXACT_DUPLICATE", "warning", first_split=split, first_line=seen[key])
                else:
                    seen[key] = line_no
                if split == "train":
                    first_train.setdefault(key, line_no)
                elif key in first_train:
                    counts["train_overlap_records"] += 1
                    issue("TRAIN_EVAL_EXACT_OVERLAP", first_split="train", first_line=first_train[key])
        if counts["lines"] == 0:
            flag(split, 0, "EMPTY_FILE", "error")
        counts["unique_conversations"] = len(seen)
        stats[split] = {**dict(counts), "messages_by_role": dict(sorted(roles.items()))}
    retained = Counter(f["code"] for f in findings)
    omitted = by_code - retained
    # Every physical line is either comparable (it has a conversation identity) or uncompared.
    coverage: dict[str, Any] = {"train": None, "eval": None}
    status = "disabled"
    if evaluation is not None:
        for split, s in stats.items():
            coverage[split] = {"records": s["lines"], "comparable": s["valid_conversations"],
                               "uncompared": s["lines"] - s["valid_conversations"]}
        status = "complete" if all(c["comparable"] and not c["uncompared"] for c in coverage.values()) else "incomplete"
    # Only structurally valid conversations are checked against the held-out lists, as for overlap.
    heldout_check: dict[str, Any] = {"status": "disabled", "rule": HELDOUT_RULE, "scope": "exact_normalized_paragraphs",
                                     "certifies_heldout_free": False, "notice": HELDOUT_NOTICE, "lists": hash_lists,
                                     "train": None, "eval": None}
    if heldout:
        for split, s in stats.items():
            heldout_check[split] = {"records": s["lines"], "checked": s["valid_conversations"],
                                    "unchecked": s["lines"] - s["valid_conversations"]}
        checked = [c for c in (heldout_check["train"], heldout_check["eval"]) if c is not None]
        heldout_check["status"] = "complete" if all(c["checked"] and not c["unchecked"] for c in checked) else "incomplete"
    return {
        "report_version": 3,
        "tool_version": __version__,
        "config": {"messages_key": messages_key, "required_fields": list(required_fields),
                   "max_findings_per_code": max_findings_per_code, "max_line_bytes": max_line_bytes,
                   "unicode_database_version": unicodedata.unidata_version,
                   "identity": "exact_ordered_role_content_pairs", "cross_split_checked": evaluation is not None},
        "overlap_check": {"status": status, "scope": "exact_match_only", "certifies_contamination_free": False,
                          "notice": OVERLAP_NOTICE, **coverage},
        "heldout_check": heldout_check,
        "splits": stats,
        "summary": {"errors": severities["error"], "warnings": severities["warning"], "by_code": dict(sorted(by_code.items()))},
        "findings_retention": {"max_per_code": max_findings_per_code, "truncated": bool(omitted),
                               "retained": len(findings), "omitted": sum(omitted.values()),
                               "retained_by_code": dict(sorted(retained.items())),
                               "omitted_by_code": dict(sorted(omitted.items()))},
        "findings": findings,
    }
