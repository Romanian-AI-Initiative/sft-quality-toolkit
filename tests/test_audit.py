import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from rai_sft_qa.audit import audit

ROOT = Path(__file__).resolve().parents[1]


def conversation(user='Întrebare fictivă?', answer='Răspuns fictiv.', **metadata):
    return {'messages': [{'role': 'user', 'content': user}, {'role': 'assistant', 'content': answer}], **metadata}


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def write(self, name, *rows):
        path = self.root / name
        path.write_bytes(b''.join((row if isinstance(row, bytes) else json.dumps(row, ensure_ascii=False).encode()) + b'\n' for row in rows))
        return path

    def codes(self, report):
        return report['summary']['by_code']

    def test_clean(self):
        p = self.write('train', conversation())
        r = audit(p)
        self.assertEqual(r['summary']['errors'], 0)
        self.assertEqual(r['summary']['warnings'], 0)
        self.assertEqual(r['splits']['train']['valid_conversations'], 1)
        self.assertFalse(r['config']['cross_split_checked'])

    def test_multiturn_system(self):
        m = conversation()['messages']
        p = self.write('train', {'messages': [{'role': 'system', 'content': 'Regulă.'}] + m + m})
        r = audit(p)
        self.assertEqual(r['summary']['errors'], 0)
        self.assertEqual(r['splits']['train']['messages_by_role'], {'assistant': 2, 'system': 1, 'user': 2})

    def test_malformed_and_blank_lines(self):
        r = audit(self.write('train', b'{bad', b' ', conversation()))
        self.assertEqual(self.codes(r), {'BLANK_LINE': 1, 'INVALID_JSON': 1})
        self.assertEqual(r['splits']['train']['invalid_records'], 2)

    def test_invalid_utf8(self):
        r = audit(self.write('train', b'\xff', conversation()))
        self.assertEqual(self.codes(r), {'INVALID_UTF8': 1})

    def test_duplicate_keys(self):
        self.assertEqual(self.codes(audit(self.write('train', b'{"messages":[],"messages":[]}'))), {'INVALID_JSON': 1})

    def test_nonstandard_constant(self):
        self.assertEqual(self.codes(audit(self.write('train', b'{"messages":[],"x":NaN}'))), {'INVALID_JSON': 1})

    def test_surrogate(self):
        self.assertEqual(self.codes(audit(self.write('train', b'{"x":"\\ud800"}'))), {'INVALID_JSON': 1})

    def test_empty_file(self):
        r = audit(self.write('train'))
        self.assertEqual(self.codes(r), {'EMPTY_FILE': 1})
        self.assertEqual(r['findings'][0]['line'], 0)

    def test_missing_messages_and_scalar(self):
        r = audit(self.write('train', {}, 7, {'messages': []}))
        self.assertEqual(self.codes(r), {'MESSAGES_NOT_NONEMPTY_LIST': 2, 'RECORD_NOT_OBJECT': 1})

    def test_bad_message(self):
        p = self.write('train', {'messages': [3, {'role': [], 'content': ''}]})
        self.assertEqual(self.codes(audit(p)), {'INVALID_CONTENT': 1, 'INVALID_ROLE': 1, 'MESSAGE_NOT_OBJECT': 1})

    def test_invalid_sequence(self):
        p = self.write('train', {'messages': [{'role': 'user', 'content': 'x'}]}, {'messages': conversation()['messages'][::-1]})
        self.assertEqual(self.codes(audit(p)), {'INVALID_TURN_SEQUENCE': 2})

    def test_unicode_warning_only(self):
        p = self.write('train', conversation('Şir fictiv', 's\u0326i'))
        r = audit(p)
        self.assertEqual(self.codes(r), {'NON_NFC_TEXT': 1, 'ROMANIAN_CEDILLA_VARIANT': 1})
        self.assertEqual(r['summary']['errors'], 0)

    def test_dedup_ignores_metadata(self):
        p = self.write('train', conversation(id=1), conversation(id=2))
        r = audit(p)
        self.assertEqual(self.codes(r), {'EXACT_DUPLICATE': 1})
        self.assertEqual(r['findings'][0]['first_line'], 1)
        self.assertEqual(r['splits']['train']['unique_conversations'], 1)

    def test_exact_not_normalized(self):
        p = self.write('train', conversation('și'), conversation('s\u0326i'))
        self.assertEqual(self.codes(audit(p)), {'NON_NFC_TEXT': 1})

    def test_overlap_and_eval_duplicate(self):
        p = self.write('train', conversation())
        q = self.write('eval', conversation(), conversation())
        r = audit(p, q)
        self.assertEqual(self.codes(r), {'EXACT_DUPLICATE': 1, 'TRAIN_EVAL_EXACT_OVERLAP': 2})
        self.assertEqual(r['splits']['eval']['train_overlap_records'], 2)
        self.assertTrue(r['config']['cross_split_checked'])

    def test_no_overlap(self):
        self.assertEqual(audit(self.write('train', conversation()), self.write('eval', conversation(answer='alt răspuns')))['summary']['errors'], 0)

    def test_config_and_required_metadata(self):
        p = self.write('train', {'turns': conversation()['messages'], 'source': ' '})
        r = audit(p, messages_key='turns', required_fields=('source', 'consent'))
        self.assertEqual(self.codes(r), {'REQUIRED_FIELD_MISSING': 2})
        self.assertEqual(r['splits']['train']['invalid_records'], 1)
        self.assertEqual(r['splits']['train']['valid_conversations'], 1)

    def test_metadata_invalid_still_detects_overlap(self):
        p = self.write('train', conversation())
        q = self.write('eval', conversation(source='fixture'))
        r = audit(p, q, required_fields=('source',))
        self.assertEqual(self.codes(r), {'REQUIRED_FIELD_MISSING': 1, 'TRAIN_EVAL_EXACT_OVERLAP': 1})

    def test_same_file_rejected(self):
        p = self.write('train', conversation())
        with self.assertRaises(ValueError):
            audit(p, p)

    def test_read_only_and_no_content_in_report(self):
        secret = 'SENSITIVE_TEST_MARKER_12345'
        p = self.write('train', conversation(secret), conversation(secret))
        original = p.read_bytes()
        report = audit(p)
        self.assertEqual(original, p.read_bytes())
        self.assertNotIn(secret, json.dumps(report))
        self.assertEqual(report, audit(p))

    def test_cli_exit_codes_and_determinism(self):
        p = self.write('train', conversation(), conversation())
        def cli(*args):
            return subprocess.run([sys.executable, '-m', 'rai_sft_qa', *map(str, args)], cwd=ROOT, capture_output=True)
        a, b = cli(p), cli(p)
        self.assertEqual(a.returncode, 0)
        self.assertEqual(a.stdout, b.stdout)
        self.assertEqual(cli(p, '--fail-on-warning').returncode, 1)
        self.assertEqual(cli(p, '--eval', p).returncode, 2)
        self.assertEqual(cli(self.root / 'missing').returncode, 2)
        self.assertEqual(cli(self.write('bad', b'no')).returncode, 1)


if __name__ == '__main__':
    unittest.main()
