"""Synthetic benchmark integrity pilot: a reference harness, not a toolkit feature or an audit.

Implements part of the G4 protocol v0.1.3-draft on the artificial fixtures in this repository.
It takes no input path on purpose. See docs/synthetic-integrity-pilot.md.
Run from the repository root: python3 -B -m pilots.synthetic_integrity
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import traceback
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any, Callable

from rai_sft_qa import __version__
from rai_sft_qa.__main__ import _is_input
from rai_sft_qa.audit import _has_surrogate, _reject_constant, _unique_object

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "pilots" / "fixtures" / "synthetic_controls.jsonl"
COMMAND = "python3 -B -m pilots.synthetic_integrity"
BASELINE = "13fa2ad80790be0b8c4aa3945043a395ee42f1e8"
PROTOCOL = "evaluation@0e62acf6424f1587cc96f6a4c4962425f260d514:docs/data-integrity-protocol.md (0.1.3-draft)"

NATIVE_MAPPING = "ro-gsm8k-reference-v1"
LOGICAL_MAPPING = "synthetic-logical-v1"  # question/solution/final_answer given explicitly by the fixture
FIELDS = ("question", "solution", "final_answer")
MANUAL_REVIEW = "candidate_for_manual_review"
REQUIRED_CONTROLS = frozenset(
    "MAP-01 MAP-02 MAP-03 MAP-04 MAP-05 MAP-06 MAP-07 map-lf-crlf "
    "data-01 data-02 data-03 data-04 data-05 data-06 data-07 data-08a data-08b data-09 "
    "VAL-01 VAL-02 VAL-03 VAL-04 VAL-05 VAL-06 VAL-07 VAL-08 VAL-09 VAL-10 INT-01 INT-02 INT-03 INT-04".split())

# Protocol section 4. str.isspace() and str.strip() use a different set.
WHITE_SPACE = "\t\n\v\f\r \u0085\u00a0\u1680" + "".join(map(chr, range(0x2000, 0x200B))) + "\u2028\u2029\u202f\u205f\u3000"


class FixtureError(ValueError):
    """The control fixture cannot be used."""


class SyntheticInterruption(Exception):
    """Deliberate fault of the interruption controls. The only error treated as an interruption."""


View = Callable[[str], "tuple[Any, str | None]"]
Predicate = Callable[[Any, Any], "tuple[bool, dict[str, Any]]"]


WHITE_SPACE_RUN = re.compile(f"[{WHITE_SPACE}]+")
CEDILLA_TO_COMMA = str.maketrans("şţŞŢ", "șțȘȚ")
THRESHOLD = (3, 5)  # inclusive 0.60; exploratory and not calibrated


def _exact_view(text: str) -> tuple[Any, str | None]:
    return text, None


def _equal(left: Any, right: Any) -> tuple[bool, dict[str, Any]]:
    return left == right, {}


def normalize_text(text: str) -> str:
    """Profile ro-text-v1, protocol section 4. Case, digits, punctuation and format characters stay."""
    text = unicodedata.normalize("NFC", text).translate(CEDILLA_TO_COMMA)
    return WHITE_SPACE_RUN.sub(" ", text).strip(" ")


def _normalized_view(text: str) -> tuple[Any, str | None]:
    text = normalize_text(text)
    return (text, None) if text else (None, "blank_post_normalization")


def _trigram_view(text: str) -> tuple[Any, str | None]:
    text, reason = _normalized_view(text)
    if reason:
        return None, reason
    if len(text) < 3:
        return None, "short_text_post_normalization"
    return {text[i:i + 3] for i in range(len(text) - 2)}, None


def _jaccard(left: Any, right: Any) -> tuple[bool, dict[str, Any]]:
    intersection, union = len(left & right), len(left | right)
    # The integer comparison decides; the score is only reported.
    return (THRESHOLD[1] * intersection >= THRESHOLD[0] * union,
            {"intersection": intersection, "union": union, "score": intersection / union})


# Configuration IDs of every protocol method; one that is not enabled is reported as not_run.
CONFIG_IDS = {"exact": "exact-v1", "normalized": "ro-text-v1", "approximate": "ro-text-v1/trigram-jaccard-0.60-exploratory"}
METHODS: dict[str, tuple[View, Predicate]] = {
    "exact": (_exact_view, _equal),
    "normalized": (_normalized_view, _equal),
    "approximate": (_trigram_view, _jaccard),
}


def ineligible(value: Any) -> str | None:
    """Reason why a field value cannot be compared, or None."""
    if value is None:
        return "missing"
    if not isinstance(value, str):
        return "invalid_type"
    return None if value.strip(WHITE_SPACE) else "blank"


def extract_reference(answer: Any) -> dict[str, Any]:
    """Split a reference answer according to protocol section 3.1, without changing any kept character."""
    result: dict[str, Any] = {"solution": None, "final_answer": None, "marker": None, "reason": None, "flags": []}
    if not isinstance(answer, str):
        return {**result, "reason": ineligible(answer)}
    parts = re.split(r"(\r\n|\n)", answer)  # line, separator, line, ...
    markers = [i for i in range(0, len(parts), 2) if re.match(r"#{3,4} ", parts[i])]
    if not markers:
        return {**result, "reason": "no_valid_marker"}
    last = markers[-1]
    result["marker"] = parts[last][:parts[last].index(" ") + 1]
    if len(markers) > 1:
        result["flags"] = ["multiple_markers"]
    if "".join(parts[last + 1:]).strip(WHITE_SPACE):
        return {**result, "reason": "content_after_marker"}
    # parts[last - 1] is the one separator that belongs to the marker, not to the solution.
    result["solution"] = "".join(parts[:last - 1]) if last else ""
    result["final_answer"] = parts[last][len(result["marker"]):]
    return result


def build_units(dataset: str, split: str, mapping: str, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Map records to logical fields. A record reference always contains the dataset and the split."""
    if mapping not in (NATIVE_MAPPING, LOGICAL_MAPPING):
        raise FixtureError(f"unknown mapping: {mapping}")
    units, seen = [], set()
    for record in records:
        if type(record.get("id")) not in (int, str):
            raise FixtureError("record id must be an integer or a string")
        ref = f"{dataset}/{split}/{record['id']}"
        if ref in seen:
            raise FixtureError(f"repeated record reference: {ref}")
        seen.add(ref)
        unit = {"ref": ref, "source": (dataset, split), "blocked": record.get("blocked"), "marker": None, "flags": []}
        failure = None
        if mapping == NATIVE_MAPPING:
            parsed = extract_reference(record.get("answer"))
            failure = parsed["reason"]
            unit.update(marker=parsed["marker"], flags=parsed["flags"], raw_answer=record.get("answer"))
            values = {"question": record.get("question"), "solution": parsed["solution"], "final_answer": parsed["final_answer"]}
        else:
            values = {field: record.get(field) for field in FIELDS}
        unit["values"] = values
        unit["reasons"] = {f: failure if failure and f != "question" else ineligible(v) for f, v in values.items()}
        units.append(unit)
    return units


def compare_scope(evaluation: list[dict[str, Any]], training: list[dict[str, Any]], fields: list[str] | tuple[str, ...],
                  methods: dict[str, tuple[View, Predicate]] = METHODS) -> dict[str, Any]:
    """Compare every evaluation unit with every training unit, field by field (protocol sections 6 and 9).

    SyntheticInterruption stops the run: nothing else is attempted, completed results stay. Any other
    exception is a defect and leaves this function, so it can never look like a partial result.

    Precedence of states: disabled method, ineligible field, blocked unit, interrupted run, comparison.
    Field eligibility is reported separately, also for a disabled method.
    """
    if {u["source"] for u in evaluation} & {u["source"] for u in training}:
        raise FixtureError("the same source subset cannot be both training and evaluation")
    pairs, summaries, coverage = [], [], []
    interruption = None

    def prepare(unit: dict[str, Any], field: str, view: View) -> tuple[Any, str | None]:
        reason = unit["reasons"][field]
        return (None, reason) if reason else view(unit["values"][field])

    for field in fields:
        for method, config_id in CONFIG_IDS.items():
            disabled = None
            if field == "final_answer" and method != "exact":
                disabled = "final_answer_exact_only"
            elif method not in methods:
                disabled = "method_disabled"
            view, predicate = METHODS["exact"] if disabled else methods[method]
            key = {"field": field, "method": method, "config_id": config_id}
            left = [(u, *prepare(u, field, view)) for u in training]
            right = [(u, *prepare(u, field, view)) for u in evaluation]
            eligible_train = sum(reason is None for _, _, reason in left)
            blocked_train = sum(reason is None and bool(u["blocked"]) for u, _, reason in left)
            states: Counter[str] = Counter()
            for ev, ev_view, ev_reason in right:
                results: Counter[str] = Counter()
                hits = 0
                for tr, tr_view, tr_reason in left:
                    match, details = None, {}
                    if disabled:
                        status, reason = "not_run", disabled
                    elif ev_reason or tr_reason:
                        status = "excluded"
                        reason = f"evaluation:{ev_reason}" if ev_reason else f"training:{tr_reason}"
                    elif ev["blocked"] or tr["blocked"]:
                        status, reason = "blocked", ev["blocked"] or tr["blocked"]
                    elif interruption:
                        status, reason = "not_run", "run_interrupted"
                    else:
                        try:
                            match, details = predicate(tr_view, ev_view)
                            status, reason = "executed", None
                        except SyntheticInterruption as exc:
                            status, reason = "failed", "operation_error"
                            interruption = {"reason": type(exc).__name__, "eval_unit_id": ev["ref"], "train_unit_id": tr["ref"], **key}
                    results[status] += 1
                    hits += match is True
                    pairs.append({"eval_unit_id": ev["ref"], "train_unit_id": tr["ref"], **key,
                                  "status": status, "match": match, "reason": reason,
                                  "eval_ineligible_reason": ev_reason, "train_ineligible_reason": tr_reason, **details})
                compared = results["executed"]
                if disabled:
                    status, reason = "not_run", disabled
                elif ev_reason:
                    status, reason = "excluded", ev_reason
                elif ev["blocked"]:
                    status, reason = "blocked", ev["blocked"]
                elif compared and compared == eligible_train:
                    status, reason = "executed", None
                elif compared:  # proposed rule from the G4 review: completed work makes it partial, not failed
                    status = "partial"
                    reason = "run_interrupted" if results["failed"] or results["not_run"] else "training_units_blocked"
                elif results["failed"]:
                    status, reason = "failed", "run_interrupted"
                elif results["not_run"]:
                    status, reason = "not_run", "run_interrupted"
                elif eligible_train:
                    status, reason = "blocked", "training_units_blocked"
                else:
                    status, reason = "not_run", "no_comparable_training_units"
                if not ev_reason:  # protocol section 9 partitions only the eligible units by state
                    states[status] += 1
                scope_match = True if hits else False if compared and compared == len(training) else None
                summaries.append({"eval_unit_id": ev["ref"], **key, "status": status, "reason": reason,
                                  "ineligible_reason": ev_reason, "scope_match": scope_match, "compared_count": compared, "hit_count": hits})
            not_prepared = eligible_train - blocked_train if disabled else 0
            ready = eligible_train - blocked_train - not_prepared
            if not evaluation or not training:
                scope = "empty"
            else:
                scope = "complete" if states["executed"] == len(evaluation) and ready == len(training) else "partial"
            # eligibility_unknown stays 0: a fixture that cannot be parsed or mapped stops the pilot instead.
            eligible_eval = sum(reason is None for _, _, reason in right)
            coverage.append({**key, "status": scope, "disabled_reason": disabled,
                             "eval": {"total": len(evaluation), "eligible": eligible_eval, "eligibility_unknown": 0,
                                      "excluded": len(evaluation) - eligible_eval,
                                      **{s: states[s] for s in ("executed", "partial", "not_run", "blocked", "failed")}},
                             "train": {"total": len(training), "eligible": eligible_train, "eligibility_unknown": 0,
                                       "excluded": len(training) - eligible_train, "ready": ready,
                                       "not_prepared": not_prepared, "blocked": blocked_train, "failed": 0}})
    text_hits = [p for p in pairs if p["match"] and p["field"] != "final_answer"]
    return {
        "run_status": "interrupted" if interruption else "completed",
        "interruption": interruption,
        "pairs": pairs,
        "summaries": summaries,
        "coverage": coverage,
        "match_counts": {
            "text_matched_eval_records": len({p["eval_unit_id"] for p in text_hits}),
            "text_matched_eval_units": len({(p["eval_unit_id"], p["field"]) for p in text_hits}),
            "text_linked_record_pairs": len({(p["eval_unit_id"], p["train_unit_id"]) for p in text_hits}),
            "shared_final_answer_pairs": sum(p["match"] is True and p["field"] == "final_answer" for p in pairs),
        },
    }


def interrupting(methods: dict[str, tuple[View, Predicate]], count: int) -> dict[str, tuple[View, Predicate]]:
    """The same methods, failing after `count` successful comparisons in total."""
    done = 0

    def wrap(predicate: Predicate) -> Predicate:
        def run(left: Any, right: Any) -> tuple[bool, dict[str, Any]]:
            nonlocal done
            if done == count:
                raise SyntheticInterruption
            done += 1
            return predicate(left, right)
        return run

    return {name: (view, wrap(predicate)) for name, (view, predicate) in methods.items()}


def _category(pair: dict[str, Any]) -> str:
    if pair["field"] == "final_answer":
        return "shared_final_answer"
    if pair["method"] == "approximate":
        return f"approximate_candidate:{pair['field']}"
    return f"{pair['method']}_{pair['field']}_overlap"


def run_comparison(case: dict[str, Any]) -> dict[str, Any]:
    """Run one comparison control. Technical matches, review routing and verdict stay separate."""
    training, evaluation = (build_units(case["dataset"], case[role]["split"], case["mapping"], case[role]["records"])
                            for role in ("training", "evaluation"))
    records = case["training"]["records"] + case["evaluation"]["records"]
    # A logical fixture is compared only on fields it supplies; absent parts are never inferred.
    fields = [f for f in FIELDS if case["mapping"] == NATIVE_MAPPING or any(f in r for r in records)]
    methods = {name: m for name, m in METHODS.items() if name not in case.get("disabled_methods", [])}
    if "interrupt_after" in case:
        methods = interrupting(methods, case["interrupt_after"])
    result = compare_scope(evaluation, training, fields, methods)
    return {**result,
            "fields_not_supplied": [f for f in FIELDS if f not in fields],
            "technical_categories": sorted({_category(p) for p in result["pairs"] if p["match"]}),
            "review_status": "pending" if case.get("g4_label") == MANUAL_REVIEW else "not_requested",
            "review_outcome": None,
            "contamination_verdict": None}


def run_extraction(case: dict[str, Any]) -> dict[str, Any]:
    unit, = build_units(case["dataset"], case["split"], NATIVE_MAPPING, [case["record"]])
    return {"record_ref": unit["ref"], "values": unit["values"], "reasons": unit["reasons"], "marker": unit["marker"],
            "flags": unit["flags"], "raw_answer_preserved": unit["raw_answer"] == case["record"]["answer"]}


def _compared_with(expected: dict[str, Any], observed: dict[str, Any]) -> dict[str, Any]:
    """The observed counterpart of every expected value, in the same shape."""
    actual: dict[str, Any] = {}
    for name in expected:
        if name in ("pairs", "summaries"):
            actual[name] = {}
            for key in expected[name]:
                rows = [r for r in observed[name] if f"{r['field']}/{r['method']}" == key]
                actual[name][key] = ([r["match"] for r in rows] if name == "pairs" else
                                     [[r["status"], r["scope_match"], r["compared_count"], r["hit_count"]] for r in rows])
        elif name == "trigram_counts":
            actual[name] = {p["field"]: [p["intersection"], p["union"]] for p in observed["pairs"]
                            if p["field"] in expected[name] and "union" in p}
        else:
            actual[name] = observed[name]
    return actual


def _check_control(case: Any) -> None:
    """Refuse a control that is malformed or that would not verify anything."""
    def need(ok: Any, problem: str) -> None:
        if not ok:
            raise FixtureError(f"control {case.get('id') if isinstance(case, dict) else None!r}: {problem}")

    def text(value: Any) -> bool:
        return isinstance(value, str) and bool(value.strip())

    need(isinstance(case, dict), "must be an object")
    need(isinstance(case.get("id"), str) and re.fullmatch(r"[A-Za-z0-9]+(-[A-Za-z0-9]+)+", case["id"]), "invalid identifier")
    need(case.get("synthetic") is True, "must be marked as synthetic")
    need(case.get("kind") in ("extraction", "comparison"), "unsupported kind")
    extraction = case["kind"] == "extraction"
    keys = {"id", "synthetic", "kind", "dataset", "expected"}
    keys |= {"split", "record"} if extraction else {"mapping", "training", "evaluation"}
    optional = set() if extraction else {"g4_label", "disabled_methods", "interrupt_after"}
    need(set(case) <= keys | optional, "unknown key")
    need(text(case.get("dataset")), "invalid dataset")
    expected = case.get("expected")
    required = ({"record_ref", "values", "reasons", "marker", "flags", "raw_answer_preserved"} if extraction else
                {"pairs", "technical_categories", "review_status", "contamination_verdict"})
    extra = set() if extraction else {"summaries", "trigram_counts", "match_counts", "run_status"}
    need(isinstance(expected, dict) and required <= set(expected) <= required | extra, "incomplete or unknown expected results")
    if extraction:
        need(text(case.get("split")), "invalid split")
        need(isinstance(case.get("record"), dict) and set(case["record"]) == {"id", "question", "answer"}, "invalid record")
        build_units(case["dataset"], case["split"], NATIVE_MAPPING, [case["record"]])
        return
    need(case.get("mapping") in (NATIVE_MAPPING, LOGICAL_MAPPING), "unknown mapping")
    fields = {"id", "blocked"} | ({"question", "answer"} if case["mapping"] == NATIVE_MAPPING else set(FIELDS))
    for role in ("training", "evaluation"):
        scope = case.get(role)
        need(isinstance(scope, dict) and set(scope) == {"split", "records"} and text(scope["split"])
             and isinstance(scope["records"], list) and scope["records"]
             and all(isinstance(r, dict) and set(r) <= fields and ("blocked" not in r or text(r["blocked"]))
                     for r in scope["records"]), f"invalid {role}")
        build_units(case["dataset"], scope["split"], case["mapping"], scope["records"])
    need(case["training"]["split"] != case["evaluation"]["split"], "both roles use the same split")
    disabled = case.get("disabled_methods", [])
    need(isinstance(disabled, list) and all(m in list(CONFIG_IDS) for m in disabled), "invalid disabled_methods")
    if "interrupt_after" in case:
        need(type(case["interrupt_after"]) is int and case["interrupt_after"] >= 0 and "run_status" in expected,
             "invalid interrupt_after, or no expected run_status")
    comparisons = {f"{field}/{method}" for field in FIELDS for method in CONFIG_IDS}
    for name, allowed in (("pairs", comparisons), ("summaries", comparisons), ("trigram_counts", set(FIELDS))):
        if name in expected:  # an empty table or list would match without checking anything
            table = expected[name]
            need(isinstance(table, dict) and table and set(table) <= allowed
                 and all(isinstance(v, list) and v for v in table.values()), f"invalid expected {name}")


def load_controls(data: bytes) -> list[dict[str, Any]]:
    """Parse and validate the whole fixture before any control is executed."""
    try:
        cases = [json.loads(line.decode("utf-8"), object_pairs_hook=_unique_object, parse_constant=_reject_constant)
                 for line in data.splitlines()]  # bytes: str.splitlines() would also split at U+0085 and U+2028
    except (ValueError, RecursionError) as exc:
        raise FixtureError(f"invalid JSON Lines: {exc}") from exc
    if _has_surrogate(cases):
        raise FixtureError("lone surrogate in a control")
    for case in cases:
        _check_control(case)
    ids = {c["id"] for c in cases}
    if len(ids) != len(cases):
        raise FixtureError("control ids must be unique")
    if REQUIRED_CONTROLS - ids:
        raise FixtureError(f"missing required controls: {', '.join(sorted(REQUIRED_CONTROLS - ids))}")
    return cases


def _git(*args: str) -> str | None:
    try:
        done = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def run_pilot(fixture: Path = FIXTURE) -> dict[str, Any]:
    data = fixture.read_bytes()
    controls = []
    for case in load_controls(data):
        observed = (run_extraction if case["kind"] == "extraction" else run_comparison)(case)
        actual = _compared_with(case["expected"], observed)
        controls.append({"id": case["id"], "kind": case["kind"], "mapping": case.get("mapping", NATIVE_MAPPING),
                         "g4_label": case.get("g4_label"), "expected": case["expected"], "actual": actual,
                         # Serialized, because 1 == True in Python.
                         "passed": json.dumps(actual, sort_keys=True) == json.dumps(case["expected"], sort_keys=True),
                         "observed": observed})
    passed = sum(c["passed"] for c in controls)
    status = _git("status", "--porcelain")
    return {
        "technical": {  # identical for equivalent runs; everything run-specific is under "run"
            "pilot": "RAI-S01-DI-03",
            "synthetic": True,
            "notice": "Artificial fixtures only. Matches are technical observations, not contamination verdicts, "
                      "and missing matches do not show the absence of contamination.",
            "protocol": PROTOCOL,
            "config_ids": CONFIG_IDS,
            "enabled_methods": list(METHODS),
            "inputs": [{"artifact": fixture.name, "sha256": hashlib.sha256(data).hexdigest(), "records": len(controls)}],
            "totals": {"controls": len(controls), "passed": passed, "failed": len(controls) - passed},
            "manual_review_queue": [c["id"] for c in controls if c["observed"].get("review_status") == "pending"],
            "controls": controls,
        },
        "run": {
            "command": COMMAND,
            "inputs_unchanged": fixture.read_bytes() == data,
            "toolkit_version": __version__,
            "toolkit_baseline": BASELINE,
            "head_commit": _git("rev-parse", "HEAD"),
            "uncommitted_changes": None if status is None else bool(status),
            "harness_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "python_version": platform.python_version(),
            "unicode_database_version": unicodedata.unidata_version,
        },
    }


def main() -> int:
    """Exit codes follow the toolkit: 0 as expected, 1 control mismatch, 2 could not run, 3 defect."""
    if sys.stderr is None:  # closed: print() would send diagnostics to stdout
        sys.stderr = open(os.devnull, "w")
    if _is_input(sys.stderr, [FIXTURE]):
        return 2  # silent: any message would be written into the fixture
    try:
        if sys.stdout is None:
            raise OSError("standard output is closed.")
        if _is_input(sys.stdout, [FIXTURE]):
            raise OSError("standard output is the input fixture; this program wrote nothing to it, "
                          "but if '>' was used, the shell has already emptied it.")
        report = run_pilot(FIXTURE)
        text = json.dumps(report, ensure_ascii=True, indent=2, sort_keys=True, allow_nan=False)
    except (OSError, FixtureError) as exc:
        print(f"Pilot could not run: {exc}", file=sys.stderr)
        return 2
    except Exception:  # a defect: no report, and never the exit code of a control mismatch
        traceback.print_exc()
        return 3
    try:
        print(text, flush=True)
    except OSError as exc:
        # Python flushes stdout again at exit; point it elsewhere so the exit code below survives.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        print(f"Report could not be written: {exc}", file=sys.stderr)
        return 2
    # Checked again after writing: output can reach the fixture through a pipe, which _is_input cannot see.
    try:
        unchanged = hashlib.sha256(FIXTURE.read_bytes()).hexdigest() == report["technical"]["inputs"][0]["sha256"]
    except OSError:
        unchanged = False
    if not (unchanged and report["run"]["inputs_unchanged"]):
        print("Input changed during the run; do not use this report.", file=sys.stderr)
        return 2
    return int(report["technical"]["totals"]["failed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
