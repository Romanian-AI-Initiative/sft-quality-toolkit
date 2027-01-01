"""Command line: python -m rai_sft_qa TRAIN.jsonl [--eval EVAL.jsonl]."""
from __future__ import annotations

import argparse
import json
import os
import stat
import sys
import traceback
from pathlib import Path
from typing import TextIO

from . import __version__
from .audit import MAX_FINDINGS_PER_CODE, MAX_LINE_BYTES, AuditConfigError, audit


def _is_input(stream: TextIO, paths: list[Path]) -> bool:
    try:
        out = os.fstat(stream.fileno())
    except (OSError, ValueError):  # no usable descriptor, e.g. a captured stream
        return False
    for path in paths:
        try:
            if stat.S_ISREG(out.st_mode) and os.path.samestat(out, path.stat()):
                return True
        except (OSError, ValueError):  # missing or unusable path: audit() reports it, still check the others
            continue
    return False


def main(argv: list[str] | None = None) -> int:
    if sys.stderr is None:  # closed: print() would send diagnostics to stdout, possibly an input file
        sys.stderr = open(os.devnull, "w")
    parser = argparse.ArgumentParser(description="Read-only SFT conversation dataset audit (provisional schema).")
    parser.add_argument("train", type=Path, help="UTF-8 JSONL training file")
    parser.add_argument("--eval", type=Path, help="Separate held-out evaluation JSONL file")
    parser.add_argument("--bakeoff-manifest", type=Path, help="Local Tokenizer Bake-off corpus/manifest.jsonl")
    parser.add_argument("--bakeoff-paragraph-hashes", type=Path, help="Local Tokenizer Bake-off heldout_paragraphs.sha256")
    parser.add_argument("--messages-key", default="messages", help="Top-level conversation list field (default: messages)")
    parser.add_argument("--require-field", action="append", default=[], metavar="NAME", help="Require a non-empty top-level field; repeat as needed")
    parser.add_argument("--fail-on-warning", action="store_true", help="Return exit 1 also for warnings")
    parser.add_argument("--max-findings-per-code", type=int, default=MAX_FINDINGS_PER_CODE, metavar="N",
                        help="Detailed findings kept per code; counters and exit code are unaffected (default: %(default)s)")
    parser.add_argument("--max-line-bytes", type=int, default=MAX_LINE_BYTES, metavar="N",
                        help="Reject longer physical lines without parsing them (default: %(default)s)")
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args(argv)
    paths = [p for p in (args.train, args.eval, args.bakeoff_manifest, args.bakeoff_paragraph_hashes) if p is not None]
    if _is_input(sys.stderr, paths):
        return 2  # silent: any diagnostic would be written into the data
    try:
        if sys.stdout is None:
            raise AuditConfigError("standard output is closed.")
        if _is_input(sys.stdout, paths):
            raise AuditConfigError("standard output is an input file; nothing was written to it by this program, "
                                   "but a '>' redirection has already emptied it.")
        result = audit(args.train, args.eval, messages_key=args.messages_key, required_fields=tuple(args.require_field),
                       max_findings_per_code=args.max_findings_per_code, max_line_bytes=args.max_line_bytes,
                       bakeoff_manifest=args.bakeoff_manifest,
                       bakeoff_paragraph_hashes=args.bakeoff_paragraph_hashes)
        report = json.dumps(result, ensure_ascii=True, indent=2, sort_keys=True, allow_nan=False)
    except (OSError, AuditConfigError) as exc:
        print(f"Audit could not run: {exc}", file=sys.stderr)
        return 2
    except MemoryError:
        print("Audit could not run: out of memory.", file=sys.stderr)
        return 2
    except Exception:  # a defect in this tool: keep the traceback, but never look like a quality result
        traceback.print_exc()
        return 3
    try:
        print(report, flush=True)
    except OSError as exc:
        # Python flushes stdout again at exit; point it elsewhere so the exit code below survives.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        print(f"Report could not be written: {exc}", file=sys.stderr)
        return 2
    summary = result["summary"]
    return int(bool(summary["errors"] or (args.fail_on_warning and summary["warnings"])))


if __name__ == "__main__":
    raise SystemExit(main())
