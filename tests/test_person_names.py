"""Person-name screening: the labelled test set."""
import hashlib
import json
import unittest
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SET_PATH = ROOT / 'tests' / 'fixtures' / 'ro_person_names_v1.jsonl'
SET_SHA256 = '1240de636311472eb5a5a5c6b0f422a2066a8cbb84004e40f38557cc0702fc68'

CATEGORIES = {
    'positive': ('full-name', 'given-cue', 'title-cue', 'genitive-dative', 'vocative', 'hyphenated', 'initials',
                 'no-diacritics', 'cedilla', 'all-caps', 'multiple-names', 'nfd', 'diminutive', 'family'),
    'negative': ('place', 'street-institution', 'organisation', 'common-word', 'sentence-initial', 'holiday-month'),
}
# Negatives whose deciding word is in none of the screening module's word lists: they test rules, not lists.
STRESS_NEGATIVE_IDS = ('ro-pn-v1-033', 'ro-pn-v1-034', 'ro-pn-v1-044', 'ro-pn-v1-046', 'ro-pn-v1-049')
RECORD_KEYS = {'id', 'text', 'spans', 'category', 'note'}
SPAN_KEYS = {'start', 'end', 'label', 'surface', 'in_lexicon'}


def load_set():
    return [json.loads(line) for line in SET_PATH.read_text(encoding='utf-8').splitlines()]


def set_digest():
    return hashlib.sha256(SET_PATH.read_bytes().replace(b'\r\n', b'\n')).hexdigest()


class TestSet(unittest.TestCase):
    """The frozen v1 set itself; does not import the detector."""

    @classmethod
    def setUpClass(cls):
        cls.records = load_set()

    def test_digest_is_frozen(self):
        self.assertEqual(set_digest(), SET_SHA256, 'the v1 set changed: publish a new version instead')

    def test_shape(self):
        self.assertEqual(len(self.records), 50)
        ids = [r['id'] for r in self.records]
        self.assertEqual(ids, [f'ro-pn-v1-{i:03d}' for i in range(1, 51)])
        for r in self.records:
            self.assertEqual(set(r), RECORD_KEYS, r['id'])
            self.assertIsInstance(r['note'], str)
            for s in r['spans']:
                self.assertEqual(set(s), SPAN_KEYS, r['id'])
                self.assertEqual(s['label'], 'PERSON')
                self.assertIsInstance(s['in_lexicon'], bool)
                self.assertEqual(r['text'][s['start']:s['end']], s['surface'], r['id'])
            starts = [(s['start'], s['end']) for s in r['spans']]
            self.assertEqual(starts, sorted(starts))
            self.assertTrue(all(a[1] <= b[0] for a, b in zip(starts, starts[1:])), r['id'])

    def test_categories_and_balance(self):
        all_categories = CATEGORIES['positive'] + CATEGORIES['negative']
        counts = {c: 0 for c in all_categories}
        for r in self.records:
            self.assertIn(r['category'], counts, r['id'])
            counts[r['category']] += 1
            expected_positive = r['category'] in CATEGORIES['positive']
            self.assertEqual(bool(r['spans']), expected_positive, r['id'])
        self.assertTrue(all(n >= 2 for n in counts.values()), counts)
        positives = sum(bool(r['spans']) for r in self.records)
        self.assertGreaterEqual(positives, 30)
        self.assertGreaterEqual(len(self.records) - positives, 18)
        by_id = {r['id']: r for r in self.records}
        self.assertGreaterEqual(len(STRESS_NEGATIVE_IDS), 5)
        self.assertTrue(all(not by_id[i]['spans'] for i in STRESS_NEGATIVE_IDS))

    def test_out_of_lexicon_quota(self):
        spans = [s for r in self.records for s in r['spans']]
        self.assertGreaterEqual(sum(not s['in_lexicon'] for s in spans) / len(spans), 0.30)

    def test_combining_marks_compose(self):
        # A mark on the wrong base letter would survive NFC as a loose combining character.
        for r in self.records:
            nfc = unicodedata.normalize('NFC', r['text'])
            self.assertFalse(any(0x300 <= ord(c) <= 0x36F for c in nfc), r['id'])
        self.assertGreaterEqual(sum(unicodedata.normalize('NFC', r['text']) != r['text'] for r in self.records), 2)


if __name__ == '__main__':
    unittest.main()
