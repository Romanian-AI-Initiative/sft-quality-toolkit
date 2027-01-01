import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from rai_sft_qa.audit import audit

HELDOUT = "Ștefan ține minte o propoziție sintetică pentru verificare."
VARIANT = "S\u0327tefan ţine minte o propoziție sintetica\u0306 pentru verificare."
SHORT = "a" * 39
BOUNDARY = "b" * 40
EXACT = "BAKEOFF_EXACT_DOCUMENT_OVERLAP"
NORMALIZED = "BAKEOFF_NORMALIZED_DOCUMENT_OVERLAP"
PARAGRAPH = "BAKEOFF_NORMALIZED_PARAGRAPH_OVERLAP"


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def conversation(content):
    return json.dumps({"messages": [{"role": "user", "content": content},
                                    {"role": "assistant", "content": "Confirm."}]}) + "\n"


class BakeoffAuditTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.train = root / "train.jsonl"
        self.manifest = root / "manifest.jsonl"
        self.paragraphs = root / "heldout_paragraphs.sha256"
        self.manifest.write_text(json.dumps({"id": "synthetic-1", "sha256": digest(HELDOUT),
                                             "sha256_normalised": digest(HELDOUT)}) + "\n", encoding="utf-8")
        self.paragraphs.write_text("\n".join(sorted(map(digest, (HELDOUT, BOUNDARY)))) + "\n",
                                   encoding="utf-8")

    def cli(self, *args, include_artifacts=True):
        cmd = [sys.executable, "-B", "-m", "rai_sft_qa", str(self.train)]
        if include_artifacts:
            cmd += ["--bakeoff-manifest", str(self.manifest), "--bakeoff-paragraph-hashes", str(self.paragraphs)]
        return subprocess.run([*cmd, *args], capture_output=True, text=True, check=False)

    def test_cli_classifies_clean_exact_and_normalized(self):
        for text, expected in (("Exemplu diferit.", []),
                               (HELDOUT, [EXACT, NORMALIZED, PARAGRAPH]),
                               (VARIANT, [NORMALIZED, PARAGRAPH])):
            with self.subTest(expected=expected):
                self.train.write_text(conversation(text), encoding="utf-8")
                result = self.cli()
                self.assertEqual(result.returncode, int(bool(expected)), result.stderr)
                report = json.loads(result.stdout)
                self.assertEqual(report["report_version"], 2)
                self.assertEqual(report["overlap_check"]["status"], "disabled")
                check = report["bakeoff_overlap_check"]
                self.assertEqual(check["status"], "complete")
                self.assertEqual(check["train"], {"records": 1, "comparable": 1, "uncompared": 0,
                                                 "messages_compared": 2, "paragraphs_compared": int(bool(expected)),
                                                 "matched_records": int(bool(expected))})
                findings = [f for f in report["findings"] if f["severity"] == "error"]
                self.assertEqual([f["code"] for f in findings], expected)
                for finding in findings:
                    self.assertEqual((finding["line"], finding["message_index"]), (1, 0))
                    if finding["code"] == PARAGRAPH:
                        self.assertEqual(finding["paragraph_index"], 0)
                    else:
                        self.assertEqual(finding["document_id"], "synthetic-1")

    def test_paragraph_boundary_and_partial_coverage(self):
        self.train.write_text(conversation(f"{SHORT}\r\n  {BOUNDARY}  \r\n{HELDOUT.upper()}") + "\n",
                              encoding="utf-8")
        report = audit(self.train, bakeoff_manifest=self.manifest, bakeoff_paragraph_hashes=self.paragraphs)
        self.assertEqual(report["summary"]["by_code"], {PARAGRAPH: 1, "BLANK_LINE": 1})
        self.assertEqual(report["findings"][0]["paragraph_index"], 1)
        self.assertEqual(report["bakeoff_overlap_check"]["status"], "incomplete")
        self.assertEqual(report["bakeoff_overlap_check"]["train"]["uncompared"], 1)
        self.assertEqual(report["bakeoff_overlap_check"]["train"]["paragraphs_compared"], 2)

    def test_retention_does_not_hide_hits(self):
        self.train.write_text(conversation(HELDOUT), encoding="utf-8")
        result = self.cli("--max-findings-per-code", "0")
        self.assertEqual(result.returncode, 1)
        report = json.loads(result.stdout)
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["summary"]["by_code"], {EXACT: 1, NORMALIZED: 1, PARAGRAPH: 1})
        self.assertEqual(report["findings_retention"]["omitted"], 3)
        self.assertEqual(report["bakeoff_overlap_check"]["train"]["matched_records"], 1)

    def test_bad_artifacts_exit_without_report(self):
        self.train.write_text(conversation(HELDOUT), encoding="utf-8")
        for path, invalid, diagnostic in (
            (self.manifest, b'{"id":"a","id":"b"}\n', "manifest line 1"),
            (self.paragraphs, b"wrong\n", "paragraph hash line 1"),
            (self.paragraphs, b"", "nonempty"),
        ):
            with self.subTest(diagnostic=diagnostic):
                original = path.read_bytes()
                path.write_bytes(invalid)
                try:
                    result = self.cli()
                finally:
                    path.write_bytes(original)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertIn(diagnostic, result.stderr)
        result = self.cli("--bakeoff-manifest", str(self.manifest), include_artifacts=False)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("both Bake-off artifacts", result.stderr)

    def test_append_redirection_cannot_modify_artifacts(self):
        self.train.write_text(conversation(HELDOUT), encoding="utf-8")
        for path, channel in ((self.manifest, "stdout"), (self.paragraphs, "stderr")):
            before = path.read_bytes()
            cmd = [sys.executable, "-B", "-m", "rai_sft_qa", str(self.train),
                   "--bakeoff-manifest", str(self.manifest), "--bakeoff-paragraph-hashes", str(self.paragraphs)]
            streams = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE}
            with path.open("ab") as output:
                streams[channel] = output
                result = subprocess.run(cmd, **streams, check=False)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(path.read_bytes(), before)
