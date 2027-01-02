"""Held-out paragraph matching (rule heldout-paragraph-v1). Artificial software fixtures only."""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from rai_sft_qa.audit import AuditConfigError, audit
from rai_sft_qa.heldout import load_hash_list, normalize, paragraph_digests

ROOT = Path(__file__).resolve().parents[1]
VECTORS = ROOT / 'examples' / 'heldout_hash_vectors.jsonl'
HELD = 'Acesta este un paragraf fictiv din corpusul de test, lung destul.'
HELD_SHA = hashlib.sha256(HELD.encode()).hexdigest()


def conversation(user='Întrebare fictivă?', answer='Răspuns fictiv.'):
    return {'messages': [{'role': 'user', 'content': user}, {'role': 'assistant', 'content': answer}]}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.hashes = self.root / 'heldout.sha256'
        self.hashes.write_text(''.join(h + '\n' for h in sorted({HELD_SHA, '0' * 64})), encoding='ascii')

    def write(self, name, *rows):
        path = self.root / name
        path.write_bytes(b''.join((r if isinstance(r, bytes) else json.dumps(r, ensure_ascii=False).encode()) + b'\n' for r in rows))
        return path

    def codes(self, report):
        return report['summary']['by_code']


class RuleTests(unittest.TestCase):
    def test_published_vectors(self):
        lines = VECTORS.read_text(encoding='utf-8').splitlines()
        self.assertGreaterEqual(len(lines), 18)
        for line in lines:
            v = json.loads(line)
            with self.subTest(v['name']):
                self.assertEqual(v['rule'], 'heldout-paragraph-v1')
                self.assertEqual(set(paragraph_digests(v['text'])), {p['sha256'] for p in v['paragraphs']})

    def test_normalize_is_idempotent_and_never_lowercases(self):
        for text in ('ŞŢşţ', 'S\u0327', 'ş\u0327\u0327', 'ROMÂNIA', 'a  b'):
            with self.subTest(text=text):
                once = normalize(text)
                self.assertEqual(normalize(once), once)
                self.assertFalse(set('şţŞŢ') & set(once))
        self.assertEqual(normalize('ROMÂNIA'), 'ROMÂNIA')


class HashListTests(Base):
    def test_valid_list(self):
        hashes, digest = load_hash_list(self.hashes)
        self.assertEqual(hashes, {HELD_SHA, '0' * 64})
        self.assertEqual(digest, hashlib.sha256(self.hashes.read_bytes()).hexdigest())

    def test_malformed_lists_are_refused(self):
        for name, data in (('empty', b''), ('upper', HELD_SHA.upper().encode() + b'\n'), ('crlf', HELD_SHA.encode() + b'\r\n'),
                           ('no_newline', HELD_SHA.encode()), ('jsonl', b'{"messages": []}\n'), ('blank', b'\n')):
            with self.subTest(name):
                path = self.root / name
                path.write_bytes(data)
                with self.assertRaises(ValueError):
                    load_hash_list(path)
                with self.assertRaises(AuditConfigError):
                    audit(self.write('train', conversation()), exclude_hashes=(path,))


class AuditTests(Base):
    def test_disabled_by_default(self):
        r = audit(self.write('train', conversation(answer=HELD)))
        self.assertEqual(r['heldout_check']['status'], 'disabled')
        self.assertEqual(r['splits']['train']['heldout_match_records'], 0)
        self.assertEqual(r['summary']['errors'], 0)
        self.assertEqual(r['report_version'], 3)

    def test_train_match_is_an_error_eval_match_a_warning(self):
        answer = f'Un rând scurt.\n  {HELD}  \nAlt rând.'
        train = self.write('train', conversation(), conversation(answer=answer))
        ev = self.write('eval', conversation(user=HELD, answer='Răspuns fictiv de evaluare.'))
        r = audit(train, ev, exclude_hashes=(self.hashes,))
        matches = [f for f in r['findings'] if f['code'] == 'HELDOUT_PARAGRAPH_MATCH']
        self.assertEqual([(f['split'], f['line'], f['message_index'], f['severity']) for f in matches],
                         [('train', 2, 1, 'error'), ('eval', 1, 0, 'warning')])
        self.assertEqual(r['splits']['train']['heldout_match_records'], 1)
        self.assertEqual(r['splits']['eval']['heldout_match_messages'], 1)
        check = r['heldout_check']
        self.assertEqual(check['status'], 'complete')
        self.assertFalse(check['certifies_heldout_free'])
        self.assertEqual(check['lists'], [{'hashes': 2, 'sha256': hashlib.sha256(self.hashes.read_bytes()).hexdigest()}])
        self.assertEqual(check['train'], {'records': 2, 'checked': 2, 'unchecked': 0})

    def test_cedilla_and_decomposed_spellings_still_match(self):
        for variant in (HELD.replace('ș', 'ş'), 'Acesta este un paragraf fictiv din corpusul de test, lung destul.',
                        HELD.replace('ș', 's\u0326')):
            with self.subTest(variant=variant):
                r = audit(self.write('train', conversation(answer=variant)), exclude_hashes=(self.hashes,))
                self.assertEqual(self.codes(r), {'HELDOUT_PARAGRAPH_MATCH': 1})

    def test_near_copies_do_not_match(self):
        for variant in (HELD.lower(), HELD.rstrip('.'), HELD.replace(' ', '  ', 1), HELD + ' Și încă ceva.'):
            with self.subTest(variant=variant):
                r = audit(self.write('train', conversation(answer=variant)), exclude_hashes=(self.hashes,))
                self.assertNotIn('HELDOUT_PARAGRAPH_MATCH', self.codes(r))

    def test_invalid_records_make_the_check_incomplete(self):
        r = audit(self.write('train', conversation(), b'{bad'), exclude_hashes=(self.hashes,))
        self.assertEqual(r['heldout_check']['status'], 'incomplete')
        self.assertEqual(r['heldout_check']['train']['unchecked'], 1)

    def test_report_holds_no_paragraph_digest(self):
        r = audit(self.write('train', conversation(answer=HELD)), exclude_hashes=(self.hashes,))
        self.assertNotIn(HELD_SHA, json.dumps(r))
        self.assertNotIn('paragraf', json.dumps(r, ensure_ascii=False))


class CliTests(Base):
    def cli(self, *args, **kwargs):
        kwargs = {'stdout': subprocess.PIPE, 'stderr': subprocess.PIPE, **kwargs}
        return subprocess.run([sys.executable, '-B', '-m', 'rai_sft_qa', *map(str, args)], cwd=ROOT, **kwargs)

    def test_exit_codes(self):
        clean = self.write('clean', conversation())
        held = self.write('held', conversation(answer=HELD))
        self.assertEqual(self.cli(clean, '--exclude-hashes', self.hashes).returncode, 0)
        done = self.cli(held, '--exclude-hashes', self.hashes)
        self.assertEqual(done.returncode, 1)
        self.assertEqual(json.loads(done.stdout)['summary']['by_code'], {'HELDOUT_PARAGRAPH_MATCH': 1})
        bad = self.root / 'bad.sha256'
        bad.write_text('not a hash\n')
        done = self.cli(clean, '--exclude-hashes', bad)
        self.assertEqual(done.returncode, 2)
        self.assertIn(b'Held-out hash list', done.stderr)

    def test_stdout_onto_the_hash_list_is_refused(self):
        clean = self.write('clean', conversation())
        before = self.hashes.read_bytes()
        with self.hashes.open('ab') as out:
            done = self.cli(clean, '--exclude-hashes', self.hashes, stdout=out)
        self.assertEqual(done.returncode, 2)
        self.assertEqual(self.hashes.read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
