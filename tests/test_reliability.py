"""Reliability and CLI safety tests. Artificial software fixtures only."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from rai_sft_qa.__main__ import main
from rai_sft_qa.audit import audit

ROOT = Path(__file__).resolve().parents[1]


def conversation(user='Întrebare fictivă?', answer='Răspuns fictiv.', **metadata):
    return {'messages': [{'role': 'user', 'content': user}, {'role': 'assistant', 'content': answer}], **metadata}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def write(self, name, *rows):
        path = self.root / name
        path.write_bytes(b''.join((r if isinstance(r, bytes) else json.dumps(r, ensure_ascii=False).encode()) + b'\n' for r in rows))
        return path

    def codes(self, report):
        return report['summary']['by_code']

    def cli(self, *args, **kwargs):
        kwargs = {'stdout': subprocess.PIPE, 'stderr': subprocess.PIPE, **kwargs}
        return subprocess.run([sys.executable, '-B', '-m', 'rai_sft_qa', *map(str, args)], cwd=ROOT, **kwargs)


class OverlapTests(Base):
    def test_overlap_is_error_and_cli_exit_1(self):
        p, q = self.write('train', conversation()), self.write('eval', conversation())
        done = self.cli(p, '--eval', q)
        self.assertEqual(done.returncode, 1)
        finding, = json.loads(done.stdout)['findings']
        self.assertEqual((finding['code'], finding['severity']), ('TRAIN_EVAL_EXACT_OVERLAP', 'error'))

    def test_references_point_to_first_occurrence_and_right_split(self):
        p = self.write('train', conversation(), conversation())
        q = self.write('eval', conversation('alta'), conversation('alta'), conversation())
        found = {(f['split'], f['line'], f['code']): (f['first_split'], f['first_line']) for f in audit(p, q)['findings']}
        self.assertEqual(found, {('train', 2, 'EXACT_DUPLICATE'): ('train', 1),
                                 ('eval', 2, 'EXACT_DUPLICATE'): ('eval', 1),
                                 ('eval', 3, 'TRAIN_EVAL_EXACT_OVERLAP'): ('train', 1)})

    def test_scope_is_declared_even_when_clean(self):
        r = audit(self.write('train', conversation()), self.write('eval', conversation('alta')))
        check = r['overlap_check']
        self.assertEqual(r['summary']['errors'], 0)
        self.assertEqual(check['scope'], 'exact_match_only')
        self.assertIs(check['certifies_contamination_free'], False)
        self.assertIn('does not certify', check['notice'])

    def test_coverage_complete(self):
        # Missing metadata does not prevent comparison.
        r = audit(self.write('train', conversation(source='x'), conversation('a')),
                  self.write('eval', conversation('b')), required_fields=('source',))
        self.assertEqual(r['overlap_check']['status'], 'complete')
        self.assertEqual(r['overlap_check']['train'], {'records': 2, 'comparable': 2, 'uncompared': 0})
        self.assertEqual(r['overlap_check']['eval'], {'records': 1, 'comparable': 1, 'uncompared': 0})

    def test_coverage_disabled(self):
        check = audit(self.write('train', conversation()))['overlap_check']
        self.assertEqual(check['status'], 'disabled')
        self.assertIsNone(check['train'])
        self.assertIsNone(check['eval'])

    def test_every_rejection_reason_is_counted_as_uncompared(self):
        good = json.dumps(conversation()).encode()
        rejected = {'utf8': b'\xff', 'blank': b'', 'syntax': b'{bad', 'bom': b'\xef\xbb\xbf' + good,
                    'nan': good[:-1] + b', "score": NaN}', 'scalar': b'7', 'key': b'{"turns": []}',
                    'message': b'{"messages": [1]}', 'sequence': b'{"messages": [{"role": "user", "content": "x"}]}',
                    'oversized': b' ' * 5000 + good}
        for side in ('train', 'eval'):
            for name, row in rejected.items():
                with self.subTest(side=side, reason=name):
                    bad, ok = self.write('bad', row, conversation('a')), self.write('ok', conversation('b'))
                    r = audit(*((bad, ok) if side == 'train' else (ok, bad)), max_line_bytes=4096)
                    check = r['overlap_check']
                    self.assertEqual(check['status'], 'incomplete')
                    self.assertEqual(check[side], {'records': 2, 'comparable': 1, 'uncompared': 1})
                    self.assertGreater(r['summary']['errors'], 0)

    def test_empty_split_is_never_complete(self):
        full, empty = self.write('full', conversation()), self.write('empty')
        for pair in ((full, empty), (empty, full)):
            self.assertEqual(audit(*pair)['overlap_check']['status'], 'incomplete')


class ValidationTests(Base):
    def test_all_cedilla_variants(self):
        for char in '\u015e\u015f\u0162\u0163':
            with self.subTest(char=char):
                r = audit(self.write('train', conversation(char)))
                self.assertEqual(self.codes(r), {'ROMANIAN_CEDILLA_VARIANT': 1})
                self.assertEqual(r['splits']['train']['romanian_cedilla_chars'], 1)

    def test_character_counters(self):
        comma, cedilla = '\u0218\u0219\u021a\u021b', '\u015e\u015f\u0162\u0163'
        s = audit(self.write('train', conversation(comma + '\u0219😀', cedilla + '\u0163\u0163')))['splits']['train']
        self.assertEqual((s['romanian_comma_chars'], s['romanian_cedilla_chars'], s['characters']), (5, 6, 12))

    def test_hardlink_rejected(self):
        p = self.write('train', conversation())
        try:
            os.link(p, self.root / 'link')
        except OSError as exc:
            self.skipTest(f'hardlinks unavailable: {exc}')
        with self.assertRaises(ValueError):
            audit(p, self.root / 'link')
        self.assertEqual(self.cli(p, '--eval', self.root / 'link').returncode, 2)

    def test_deep_nesting_is_reported_not_raised(self):
        r = audit(self.write('train', b'[' * 200000 + b']' * 200000, conversation()))
        self.assertEqual(self.codes(r), {'INVALID_JSON': 1})
        self.assertEqual(r['splits']['train']['valid_conversations'], 1)

    def test_empty_field_names(self):
        p = self.write('train', conversation())
        for kwargs in ({'messages_key': ' '}, {'required_fields': ('ok', '')}):
            with self.subTest(kwargs), self.assertRaises(ValueError):
                audit(p, **kwargs)

    def test_required_metadata_presence(self):
        for value, missing in ((None, 1), ('', 1), ([], 1), ({}, 1), (False, 0), (0, 0), ('x', 0)):
            with self.subTest(value=value):
                r = audit(self.write('train', conversation(source=value)), required_fields=('source',))
                self.assertEqual(self.codes(r).get('REQUIRED_FIELD_MISSING', 0), missing)

    def test_surrogate_positions(self):
        for row in (b'{"\\ud800": 1}', b'{"x": ["\\udfff"]}', b'{"x": {"y": "a\\ud800b"}}'):
            with self.subTest(row=row):
                self.assertEqual(self.codes(audit(self.write('train', row))), {'INVALID_JSON': 1})
        emoji = json.dumps(conversation('😀')).encode()  # valid escaped surrogate pair
        self.assertIn(b'\\ud83d\\ude00', emoji)
        self.assertEqual(self.codes(audit(self.write('train', emoji))), {})


class LimitTests(Base):
    def test_truncation_keeps_totals_and_order(self):
        p = self.write('train', *[conversation(f'\u015f{i}') for i in range(5)], b'{bad')
        full, cut = audit(p), audit(p, max_findings_per_code=2)
        self.assertEqual(cut['summary'], full['summary'])
        self.assertEqual(cut['splits'], full['splits'])
        self.assertEqual([(f['code'], f['line']) for f in cut['findings']],
                         [('ROMANIAN_CEDILLA_VARIANT', 1), ('ROMANIAN_CEDILLA_VARIANT', 2), ('INVALID_JSON', 6)])
        self.assertEqual(cut['findings_retention'], {
            'max_per_code': 2, 'truncated': True, 'retained': 3, 'omitted': 3,
            'retained_by_code': {'INVALID_JSON': 1, 'ROMANIAN_CEDILLA_VARIANT': 2},
            'omitted_by_code': {'ROMANIAN_CEDILLA_VARIANT': 3}})
        self.assertFalse(full['findings_retention']['truncated'])
        self.assertEqual(full['findings_retention']['omitted'], 0)

    def test_default_limit(self):
        r = audit(self.write('train', {'messages': [0] * 1001}))
        self.assertEqual((len(r['findings']), self.codes(r)), (1000, {'MESSAGE_NOT_OBJECT': 1001}))
        self.assertEqual(r['splits']['train']['invalid_records'], 1)

    def test_omitted_errors_still_mark_records_invalid_and_fail(self):
        p = self.write('train', *[{'messages': [0]}] * 3)
        self.assertEqual(audit(p, max_findings_per_code=0)['splits']['train']['invalid_records'], 3)
        q = self.write('warn', conversation('\u015f'))
        for limit in (0, 1, 1000):
            with self.subTest(limit=limit):
                option = ('--max-findings-per-code', limit)
                self.assertEqual(self.cli(p, *option).returncode, 1)
                self.assertEqual(self.cli(q, *option).returncode, 0)
                self.assertEqual(self.cli(q, '--fail-on-warning', *option).returncode, 1)

    def test_line_limit_boundary_and_recovery(self):
        row = json.dumps(conversation()).encode()
        size = len(row) + 1  # the terminator counts
        for limit, codes in ((size, {}), (size - 1, {'LINE_TOO_LARGE': 1}), (10, {'LINE_TOO_LARGE': 1})):
            with self.subTest(limit=limit):
                r = audit(self.write('train', row), max_line_bytes=limit)
                self.assertEqual((self.codes(r), r['splits']['train']['lines']), (codes, 1))
        self.assertEqual(self.cli(self.write('train', row), '--max-line-bytes', 10).returncode, 1)
        # Longer than the drain buffer, and the following lines keep their numbers.
        r = audit(self.write('train', b'x' * 200000, row, b'{bad'), max_line_bytes=size)
        self.assertEqual([(f['line'], f['code']) for f in r['findings']], [(1, 'LINE_TOO_LARGE'), (3, 'INVALID_JSON')])
        self.assertEqual(r['splits']['train']['valid_conversations'], 1)

    def test_invalid_limits(self):
        p = self.write('train', conversation())
        for kwargs in ({'max_findings_per_code': -1}, {'max_line_bytes': 0}, {'max_line_bytes': sys.maxsize}):
            with self.subTest(kwargs), self.assertRaises(ValueError):
                audit(p, **kwargs)
        self.assertEqual(self.cli(p, '--max-findings-per-code', -1).returncode, 2)


class CliTests(Base):
    def test_stdout_to_input_is_refused(self):
        for option in ((), ('--eval',)):
            with self.subTest(option=option):
                target, other = self.write('target', conversation()), self.write('other', conversation('b'))
                before = target.read_bytes()
                args = (target,) if not option else (other, '--eval', target)
                with target.open('ab') as out:
                    done = self.cli(*args, stdout=out)
                self.assertEqual(done.returncode, 2)
                self.assertIn(b'standard output', done.stderr)
                self.assertEqual(target.read_bytes(), before)

    def test_no_output_stream_modifies_an_input(self):
        target, other = self.write('target', conversation()), self.write('other', conversation('b'))
        link, missing = self.root / 'link', self.root / 'missing'
        try:
            os.link(target, link)
        except OSError:
            link = target
        before = target.read_bytes()
        commands = {'train': (target,), 'eval': (other, '--eval', target), 'hardlink': (link,),
                    'eval missing': (target, '--eval', missing), 'train missing': (missing, '--eval', target),
                    'same file twice': (target, '--eval', link), 'bad option value': (target, '--max-line-bytes', 0),
                    'quality errors': (target, '--require-field', 'absent')}
        for streams in (('stdout',), ('stderr',), ('stdout', 'stderr')):
            for name, args in commands.items():
                with self.subTest(streams=streams, command=name), target.open('ab') as out:
                    done = self.cli(*args, **dict.fromkeys(streams, out))
                    self.assertEqual(done.returncode, 2)
                    self.assertEqual(target.read_bytes(), before)
                    self.assertFalse(done.stdout)
                    if 'stderr' not in streams:
                        self.assertIn(b'standard output is an input', done.stderr)

    @unittest.skipUnless(os.name == 'posix', 'needs a POSIX shell')
    def test_closed_stderr_does_not_divert_diagnostics_to_stdout(self):
        target = self.write('target', conversation())
        before = target.read_bytes()
        for args in ('"$2"', '"$2" --eval "$2.missing"'):
            with self.subTest(args=args):
                done = subprocess.run(['sh', '-c', f'"$1" -B -m rai_sft_qa {args} >> "$2" 2>&-', 'sh', sys.executable, str(target)], cwd=ROOT)
                self.assertEqual((done.returncode, target.read_bytes()), (2, before))

    def test_stderr_to_other_file_keeps_diagnostics(self):
        log = self.root / 'log'
        with log.open('wb') as handle:
            self.assertEqual(self.cli(self.root / 'missing', stderr=handle).returncode, 2)
        self.assertIn(b'Audit could not run', log.read_bytes())

    def test_stdout_to_other_file_works(self):
        p, out = self.write('train', conversation()), self.root / 'report.json'
        with out.open('wb') as handle:
            self.assertEqual(self.cli(p, stdout=handle).returncode, 0)
        self.assertEqual(json.loads(out.read_bytes())['summary']['errors'], 0)

    @unittest.skipUnless(os.path.exists('/dev/full'), 'needs /dev/full')
    def test_output_failure_is_operational(self):
        with open('/dev/full', 'wb') as full:
            done = self.cli(self.write('train', conversation()), stdout=full)
        self.assertEqual(done.returncode, 2)
        self.assertNotIn(b'Traceback', done.stderr)

    def test_closed_stdout_is_operational(self):
        err = io.StringIO()
        with mock.patch('sys.stdout', None), contextlib.redirect_stderr(err):
            self.assertEqual(main([str(self.write('train', conversation()))]), 2)
        self.assertIn('closed', err.getvalue())

    def run_main_raising(self, exc):
        err = io.StringIO()
        with mock.patch('rai_sft_qa.__main__.audit', side_effect=exc), contextlib.redirect_stderr(err):
            return main([str(self.write('train', conversation()))]), err.getvalue()

    def test_memory_exhaustion_is_operational(self):
        code, err = self.run_main_raising(MemoryError())
        self.assertEqual(code, 2)
        self.assertIn('memory', err)

    def test_programming_defects_stay_visible(self):
        for exc in (ValueError('defect'), KeyError('defect')):
            with self.subTest(exc=exc):
                code, err = self.run_main_raising(exc)
                self.assertEqual(code, 3)
                self.assertIn('Traceback', err)


if __name__ == '__main__':
    unittest.main()
