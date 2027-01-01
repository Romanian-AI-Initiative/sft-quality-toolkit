"""Person-name screening: the labelled test set, the detector's measured quality, and the audit integration."""
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import time
import unittest
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SET_PATH = ROOT / 'tests' / 'fixtures' / 'ro_person_names_v1.jsonl'
SET_SHA256 = '1240de636311472eb5a5a5c6b0f422a2066a8cbb84004e40f38557cc0702fc68'
PREDICTED_SPANS_SHA256 = '90fb57835ee3734b1b3ecb2398456bd9e736e9e57dca93fcbfbc3ef3bee49ac6'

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


def surface_tokens(surface):
    return [t for t in re.split(r'[\s-]+', surface) if t and not (len(t) == 2 and t.endswith('.'))]


def pair_overlaps(gold, pred):
    """Greedy one-to-one pairing in order of start: pairs sharing at least one code point."""
    used, matched = set(), 0
    for g in sorted(gold):
        for k, p in enumerate(sorted(pred)):
            if k not in used and p[0] < g[1] and g[0] < p[1]:
                used.add(k)
                matched += 1
                break
    return matched


def measure(records, screen):
    m = {'tp': 0, 'fp': 0, 'gold': 0, 'overlap': 0, 'oov_gold': 0, 'oov_tp': 0, 'neg_flagged': 0,
         'stress_flagged': 0, 'per_category': {}, 'predictions': []}
    for r in records:
        pred = [(p.start, p.end) for p in screen(r['text'])]
        m['predictions'].append([r['id'], [list(p) for p in screen(r['text'])]])
        gold = [(s['start'], s['end']) for s in r['spans']]
        hits = set(pred) & set(gold)
        m['tp'] += len(hits)
        m['fp'] += len(pred) - len(hits)
        m['gold'] += len(gold)
        m['overlap'] += pair_overlaps(gold, pred)
        for s in r['spans']:
            if not s['in_lexicon']:
                m['oov_gold'] += 1
                m['oov_tp'] += (s['start'], s['end']) in hits
        if not gold and pred:
            m['neg_flagged'] += 1
            m['stress_flagged'] += r['id'] in STRESS_NEGATIVE_IDS
        c = m['per_category'].setdefault(r['category'], [0, 0, 0])  # tp, fp, fn
        c[0] += len(hits)
        c[1] += len(pred) - len(hits)
        c[2] += len(gold) - len(hits)
    return m


def report(m):
    lines = [f"TP {m['tp']} FP {m['fp']} FN {m['gold'] - m['tp']} (gold {m['gold']}); overlap {m['overlap']}; "
             f"out-of-lexicon {m['oov_tp']}/{m['oov_gold']}; negatives flagged {m['neg_flagged']} "
             f"(stress {m['stress_flagged']})"]
    lines += [f'  {c}: tp {v[0]} fp {v[1]} fn {v[2]}' for c, v in sorted(m['per_category'].items())]
    return '\n'.join(lines)


class ScreeningTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Imported here so that TestSet runs on its own before the detector exists.
        from rai_sft_qa import screening
        cls.s = screening
        cls.records = load_set()


class TestMetrics(ScreeningTestCase):
    def test_targets(self):
        m = measure(self.records, self.s.screen)
        msg = report(m)
        predicted = m['tp'] + m['fp']
        self.assertGreater(predicted, 0, msg)
        self.assertGreaterEqual(m['tp'] / predicted, 0.90, msg)  # exact precision
        self.assertGreaterEqual(m['tp'] / m['gold'], 0.90, msg)  # exact recall
        self.assertGreaterEqual(m['overlap'] / m['gold'], 0.95, msg)
        self.assertGreaterEqual(m['oov_tp'] / m['oov_gold'], 0.75, msg)
        self.assertLessEqual(m['neg_flagged'], 2, msg)

    def test_predictions_are_stable_across_python_versions(self):
        m = measure(self.records, self.s.screen)
        blob = json.dumps(m['predictions'], ensure_ascii=True, separators=(',', ':')).encode()
        self.assertEqual(hashlib.sha256(blob).hexdigest(), PREDICTED_SPANS_SHA256, report(m))

    def test_deterministic(self):
        for r in self.records:
            self.assertEqual(self.s.screen(r['text']), self.s.screen(r['text']))

    def test_in_lexicon_flags_match_the_lexicon(self):
        for r in self.records:
            for span in r['spans']:
                flag = any(self.s.in_lexicon(self.s.fold(t)) for t in surface_tokens(span['surface']))
                self.assertEqual(flag, span['in_lexicon'], (r['id'], span['surface']))
        for word, base in (('Mariei', 'maria'), ('Popescului', 'popescu'), ('Radule', 'radu')):
            self.assertIn(base, self.s.candidate_bases(self.s.fold(word)))

    def test_rule_ids(self):
        vocabulary = self.s.CUE_WORDS | self.s.GIVEN_NAMES | self.s.SURNAMES
        for rule in self.s.RULES:
            profile, _, name = rule.partition('/')
            self.assertEqual(profile, self.s.PROFILE)
            self.assertRegex(name, r'^[a-z]+(-[a-z]+)*$')
            self.assertFalse(set(name.split('-')) & vocabulary, rule)
        for r in self.records:
            self.assertTrue(all(p.rule in self.s.RULES and p.kind == 'PERSON' for p in self.s.screen(r['text'])))

    def test_no_unicode_database(self):
        source = Path(self.s.__file__).read_text(encoding='utf-8')
        for needle in ('unicodedata', 'isalpha', 'isupper', 'islower', '.lower(', '.upper(', 'casefold'):
            self.assertNotIn(needle, source)
        # U+1DF00 is a letter only since Unicode 14: it must split words and never count as a capital.
        text = 'Am vorbit cu Ana\U0001DF00Maria azi.'
        spans = self.s.screen(text)
        self.assertTrue(all(text[p.start:p.end] in ('Ana', 'Maria') for p in spans), spans)
        self.assertEqual(self.s.screen('\U0001DF00on Popescu'), self.s.screen(' on Popescu'))

    def test_combining_marks_stay_with_their_letter(self):
        texts = ['Consultația cu dr. Moca\u0306nescu durează.', 'Salut, Ionut\u0326 Laza\u0306rescu.']
        for text in texts + [r['text'] for r in self.records]:
            for p in self.s.screen(text):
                self.assertFalse(p.end < len(text) and 0x300 <= ord(text[p.end]) <= 0x36F, text)
                self.assertFalse(0x300 <= ord(text[p.start]) <= 0x36F, text)
        text = 'Am vorbit cu Ionut\u0326 Stoica.'
        self.assertEqual([text[p.start:p.end] for p in self.s.screen(text)], ['Ionut\u0326 Stoica'])

    def test_adjacency_and_sentence_boundaries(self):
        cases = {
            'Am vorbit cu Andrei, Popa a plecat.': ['Andrei'],  # a comma separates names
            'Mâine pleacă sora. Plecarea e la opt.': [],  # a period after a non-abbreviation ends the sentence
            'Am întrebat-o pe mama: Pleci mâine?': [],  # a colon ends the sentence
            'Dl. Vintilă a sosit.': ['Vintilă'],  # the period of an abbreviation cue is skipped
            'Raportul lui I. Vârtoianu e gata.': ['I. Vârtoianu'],  # an initial keeps its period
            'NOTĂ: DNA. ELENA VÂRTOIANU SEMNEAZĂ.': ['ELENA VÂRTOIANU'],  # all caps: cue, lexicon or suffix only
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual([text[p.start:p.end] for p in self.s.screen(text)], expected)

    def test_blockers_and_stop_words_never_join_a_name(self):
        for text in ('Am ajuns la Sfântu Gheorghe.', 'De Sfântul Andrei am plecat.', 'Spitalul Ion Dinu e nou.',
                     'Biserica Sfânta Maria e veche.'):
            self.assertEqual(self.s.screen(text), [], text)
        text = 'Familia Stoica a sosit.'
        self.assertEqual([text[p.start:p.end] for p in self.s.screen(text)], ['Stoica'])

    def test_regressions_from_review(self):
        cases = {
            'Am mers la bibliotecă. Ion Popescu a venit.': ['Ion Popescu'],  # a blocker does not cross a sentence
            'Am coborât în gară, Maria Ionescu ne aștepta.': ['Maria Ionescu'],  # nor a comma
            'Vreau ca Ion Popescu sa vina.': ['Ion Popescu'],  # "sa" (să without diacritics) is not the marker SA
            'Liceul Teoretic „Ion Creangă” e vechi.': [],  # quotes between a blocker and the name it introduces
            'Aurora Boreală e frumoasă.': [],  # an ambiguous given name needs a surname-like partner
            'Camelia a înflorit.': [],
            'Sună Ionescu mâine.': [],  # a sentence-initial word outside the lexicon is not a partner
            'Biserica Sf. Nicolae e veche.': [],  # the period of an abbreviated blocker is skipped
            'De Sf. Andrei plecăm.': [],
            'Sfintei Maria i s-au adus flori.': [],  # oblique forms of sfânt are blockers
            'Locuiesc pe Str. Mihai Eminescu nr. 5.': [],
            'VREAU SA VINA ION POPESCU SA SEMNEZE.': ['ION POPESCU'],  # all caps: SA is "să", not a company marker
            'Lucrez la Dobrescu Srl de ieri.': [],  # title-case company marker
            'I-am dat cheia d-lui Vârlan.': ['Vârlan'],  # oblique abbreviated title
            'Am vorbit cu Sorin\u00a0Bâlc ieri.': ['Sorin\u00a0Bâlc'],  # no-break space inside a name
            'CONTRACTUL CU ION POPESCU SA E SEMNAT.': ['ION POPESCU'],  # one-letter words do not hide all caps
            'Mâncăm paste cu sos. Maria a gătit.': ['Maria'],  # "sos" (sauce) is not an abbreviation
            'Am lucrat la Ion Popescu Construct SRL.': [],  # marker after one more capitalised word
            'Firma e Vasile Ionescu SRL-D.': [],
            'SF. NICOLAE E PATRONUL.': [],  # capital SF before a word in capitals is the abbreviation
            'Am trimis SOS. Ion Popescu a răspuns.': ['Ion Popescu'],  # SOS before a title-case word is not
            'Biserica sf. Nicolae e veche.': [],  # lower-case sf. keeps its period
        }
        self.check(cases)

    def check(self, cases):
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual([text[p.start:p.end] for p in self.s.screen(text)], expected)

    def test_surnames_spelled_with_a_circumflex(self):
        self.check({
            'Dosarul lui Pârvu a fost trimis.': ['Pârvu'],  # listed as pirvu
            'Raportul a fost semnat de A. Cârstea.': ['A. Cârstea'],  # listed as cirstea
            'Dosarul lui Pîrvu a fost trimis.': ['Pîrvu'],
        })

    def test_genitive_common_nouns_are_not_surnames(self):
        self.check({
            'După sfârșitul Războiului Rece a urmat o perioadă nouă.': [],  # razboi-ului, not a -oiu surname
            'Am navigat pe apele Oceanului Atlantic.': [],  # ocean-ului, not an -eanu surname
            'Casa Ionescului Radu e nouă.': ['Ionescului Radu'],  # a genitive surname next to a given name
            'Cartea lui Popescului e nouă.': ['Popescului'],
        })

    def test_cues_and_blockers(self):
        self.check({
            # An abbreviation in capitals without its period, or conf., is a weak cue: it needs a known or
            # suffixed name after it.
            'Procurorii DNA Ploiești au deschis o anchetă.': [],
            'Textul este conf. Legii nr. 123.': [],
            'DR IONESCU A SEMNAT.': ['IONESCU'],
            'DL PAMFIL ȘERBĂNESCU A VENIT.': ['PAMFIL ȘERBĂNESCU'],
            'DNA. ELENA VÂRTOIANU A VENIT.': ['ELENA VÂRTOIANU'],
            'Dna Ionescu a venit.': ['Ionescu'],
            'Conf. dr. Vârlan predă.': ['Vârlan'],
            'DL VINTILĂ A VENIT.': [],  # documented: an unlisted surname after a weak cue is missed
            'DR Vârlan a semnat.': [],
            # Oblique forms of blocker nouns.
            'Elevii Școlii Mihai Eminescu au câștigat concursul.': [],
            'Medicii Spitalului Ion Popescu au plecat.': [],
            'Locuitorii Străzii Ion Popescu protestează.': [],
            'ELEVII ȘCOLII MIHAI EMINESCU AU CÂȘTIGAT.': [],
            # In lower case a genitive noun usually ends a phrase before the name (no comma needed).
            'Administratorul firmei Ion Popescu a semnat.': ['Ion Popescu'],
            'Reprezentantul legal al societății Ion Popescu a semnat.': ['Ion Popescu'],
            'După finala concursului Maria a plâns.': ['Maria'],
            'În holul spitalului Ion Popescu aștepta.': ['Ion Popescu'],
            'Pe peronul gării Maria aștepta.': ['Maria'],
            # Street, place and school names are written with a lower-case noun: these forms block in any case.
            'Locuiește la capătul străzii Tudor Albescu.': [],
            'Intrarea parcului Sorin Vlăduțeanu e închisă.': [],
            'Elevii liceului Tudor Albescu au câștigat.': [],
            # Quotes after a lower-case noun, or a capitalised word after a lower-case place noun, introduce a proper name.
            'Elevii școlii „Sorin Vlăduțeanu” au venit.': [],
            'Medicii spitalului „Ion Popescu” au plecat.': [],
            'Elevii școlii Gimnaziale Tudor Albescu au venit.': [],
            # Only a place genitive blocks across a capitalised word; a firm or event name before a person does not.
            'După finala concursului Eurovision Maria Popescu a plâns.': ['Maria Popescu'],
            'Directorul firmei Dacia Ion Popescu a semnat.': ['Ion Popescu'],
            # A closing quote ends an earlier phrase; only an opening one introduces a proper name.
            'Am citit „raportul firmei” Ion Popescu a semnat.': ['Ion Popescu'],
            'Am citit "raportul firmei" Ion Popescu a semnat.': ['Ion Popescu'],
            # Vocative title.
            'Bună ziua, domnule Vârlan, luați loc.': ['Vârlan'],
            'Domnule Președinte, vă scriu.': [],
            'Stimate Domnule Profesor, vă scriu.': [],
            # Office nouns are weak title cues: the word after them must be a known or suffixed name.
            'Doamna Director a semnat.': [],
            'Directorul General a semnat.': [],
            'Primarul Capitalei a vorbit.': [],
            'Domnul Profesor Ionescu predă.': ['Ionescu'],
            'Am vorbit cu Profesor Ionescu ieri.': ['Ionescu'],
            'A venit Inspector Popescu.': ['Popescu'],
            'Prof. Doctor Ionescu predă.': ['Ionescu'],
            'Profesor Maria Ionescu predă.': ['Maria Ionescu'],
            'Ministrul Sănătății Ion Popescu a venit.': ['Ion Popescu'],
            'Primarul Capitalei Ion Popescu a vorbit.': ['Ion Popescu'],
            'Președintele Senatului Ion Popescu a vorbit.': ['Ion Popescu'],
            'Doamna Doctor Vârlan a venit.': [],  # documented: an unlisted surname after an office noun is missed
            # The vocative -le belongs to masculine names; Sandale and Anale are not Sanda and Ana.
            'Sandale noi am cumpărat ieri.': [],
            'Anale de istorie au apărut ieri.': [],
            'Radule, vino!': ['Radule'],
        })

    def test_business_names(self):
        self.check({
            'Ion Popescu PFA a emis factura.': ['Ion Popescu'],  # a PFA name is the person's own name
            'Factura vine de la Popescu Ion PFA.': ['Popescu Ion'],
            'Ion Popescu SRL a emis factura.': [],  # a company named after a person
            'A venit Pfa Popescu.': [],  # PFA itself is never part of a name
        })

    def test_documented_limits(self):
        # Behaviour the README lists as a limitation; a change here needs a README change too.
        self.check({
            'Delegatul radu morărescu a semnat.': [],  # a name must start with a capital letter
            'A semnat iULIA Dobre.': [],
            'Raportul e semnat de R. M. Sârbu.': [],  # initials need a listed or suffixed surname
            'Popescu a semnat.': [],  # a surname on its own is not reported
            'A venit cu Ionescu.': [],
            'Am fost ieri la Alba Iulia cu trenul.': [],  # the last word of a proper name inside a sentence
            'Am vorbit cu Buzdugan Ilinca ieri.': [],
            'Alba Iulia este un oraș frumos.': ['Iulia'],  # at the start of a sentence the exception does not apply
            'Orașe vizitate: Alba Iulia, Sibiu.': ['Iulia'],
        })


class TestRobustness(ScreeningTestCase):
    def test_linear_time_on_hostile_input(self):
        # Each piece is timed on its own: a run that never completes a name must not be rescanned per token.
        pieces = {
            'hyphen chain': 'Ana-' * 50000 + 'Maria',
            'initials only': ' I.' * 70000,
            'surnames only': ' Popescu' * 25000,
            'abbreviation cues only': ' Dl.' * 50000,
            'cues without names': ' fratele' * 25000,
            'capitals only': ' Ana' * 50000,
            'all caps': ' ANA' * 50000,
            'mixed': 'Doamna Elena Dobrescu și A. Popa, lui Radu. ' * 5000,
        }
        for label, text in pieces.items():
            with self.subTest(label):
                self.assertGreaterEqual(len(text), 200_000)
                started = time.monotonic()
                self.s.screen(text)
                self.assertLess(time.monotonic() - started, 10)


class TestAudit(unittest.TestCase):
    def setUp(self):
        from rai_sft_qa.audit import audit
        self.audit = audit
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.records = load_set()

    def write(self, rows):
        path = self.root / 'train.jsonl'
        path.write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows), encoding='utf-8')
        return path

    def set_as_conversations(self):
        return [{'messages': [{'role': 'user', 'content': r['text']},
                              {'role': 'assistant', 'content': 'Răspuns fictiv.'}]} for r in self.records]

    def test_warnings_carry_locations_only(self):
        from rai_sft_qa import screening
        path = self.write(self.set_as_conversations())
        report = self.audit(path, screens=('person-names',))
        expected = [(i + 1, screening.screen(r['text'])) for i, r in enumerate(self.records)]
        expected = [(line, spans) for line, spans in expected if spans]
        found = [f for f in report['findings'] if f['code'] == 'PERSON_NAME_CANDIDATE']
        self.assertEqual([f['line'] for f in found], [line for line, _ in expected])
        for f, (_, spans) in zip(found, expected):
            self.assertEqual(f['severity'], 'warning')
            self.assertEqual(f['message_index'], 0)
            self.assertEqual(f['span_count'], len(spans))
            self.assertEqual(f['spans'], [{'start': p.start, 'end': p.end, 'rule': p.rule} for p in spans][:5])
            self.assertEqual(f['spans_truncated'], len(spans) > 5)
        stats = report['splits']['train']
        self.assertEqual(stats['person_name_messages'], len(expected))
        self.assertEqual(stats['person_name_spans'], sum(len(s) for _, s in expected))
        self.assertEqual(report['config']['screens'], {'person-names': 'ro-person-v1'})

    def test_report_leaks_no_names_or_cues(self):
        from rai_sft_qa import screening
        report = self.audit(self.write(self.set_as_conversations()), screens=('person-names',))
        values = []

        def walk(node):
            if isinstance(node, dict):
                for v in node.values():
                    walk(v)
            elif isinstance(node, list):
                for v in node:
                    walk(v)
            elif isinstance(node, str):
                values.append(node)
        walk(report)
        words = {s['surface'] for r in self.records for s in r['spans']} | set(screening.CUE_WORDS)
        for value in values:
            for word in words:
                self.assertIsNone(re.search(rf'(?<!\w){re.escape(word)}(?!\w)', value, re.IGNORECASE), (word, value))

    def test_span_list_is_capped(self):
        text = 'Au venit Ana Dobrescu, Ion Popa, Elena Stoica, Radu Dinu, Maria Pop, Dan Ene și Vasile Toma.'
        report = self.audit(self.write([{'messages': [{'role': 'user', 'content': text},
                                                      {'role': 'assistant', 'content': 'Bine.'}]}]),
                            screens=('person-names',))
        (f,) = [f for f in report['findings'] if f['code'] == 'PERSON_NAME_CANDIDATE']
        self.assertEqual(f['span_count'], 7)
        self.assertEqual(len(f['spans']), 5)
        self.assertTrue(f['spans_truncated'])

    def test_every_role_and_rejected_records_are_screened(self):
        rows = [
            {'messages': [{'role': 'system', 'content': 'Ești asistentul doamnei Elena Dobrescu.'},
                          {'role': 'user', 'content': 'Salut.'},
                          {'role': 'assistant', 'content': 'I-am scris lui Radu Dinu.'}]},
            {'messages': [{'role': 'assistant', 'content': 'Vorbește cu Andrei Popa.'}]},  # invalid turn order
            {'messages': [{'role': 'tool', 'content': 'Ion Popa.'},  # invalid role: not screened
                          {'role': 'user', 'content': 'Salut.'}]},
        ]
        report = self.audit(self.write(rows), screens=('person-names',))
        found = [(f['line'], f['message_index']) for f in report['findings'] if f['code'] == 'PERSON_NAME_CANDIDATE']
        self.assertEqual(found, [(1, 0), (1, 2), (2, 0)])
        self.assertIn('INVALID_TURN_SEQUENCE', report['summary']['by_code'])
        stats = report['splits']['train']
        self.assertEqual((stats['person_name_messages'], stats['person_name_spans']), (3, 3))
        self.assertEqual(stats['person_name_screened_messages'], 5)  # every message that passes role and content checks
        self.assertEqual(stats['messages'], 3)  # valid conversations only, unchanged meaning

    def test_long_messages_are_counted_not_screened(self):
        from unittest import mock
        from rai_sft_qa import audit as audit_module
        self.assertEqual(audit_module.MAX_SCREEN_CHARS, 1_000_000)
        at_cap = 'Ion Popa a venit.'
        rows = [{'messages': [{'role': 'user', 'content': at_cap},
                              {'role': 'assistant', 'content': at_cap + ' '}]}]  # one character over the cap
        with mock.patch.object(audit_module, 'MAX_SCREEN_CHARS', len(at_cap)):
            report = self.audit(self.write(rows), screens=('person-names',))
        found = [f['message_index'] for f in report['findings'] if f['code'] == 'PERSON_NAME_CANDIDATE']
        self.assertEqual(found, [0])
        stats = report['splits']['train']
        self.assertEqual((stats['person_name_screened_messages'], stats['person_name_unscreened_messages']), (1, 1))
        # Screened and unscreened together are every message that passes the role and content checks.
        self.assertEqual(stats['person_name_screened_messages'] + stats['person_name_unscreened_messages'], 2)
        self.assertNotIn('person_name_unscreened_messages', self.audit(self.write(rows))['splits']['train'])

    def test_findings_limit_applies(self):
        report = self.audit(self.write(self.set_as_conversations()), screens=('person-names',), max_findings_per_code=1)
        kept = [f for f in report['findings'] if f['code'] == 'PERSON_NAME_CANDIDATE']
        self.assertEqual(len(kept), 1)
        self.assertTrue(report['findings_retention']['truncated'])

    def test_off_by_default(self):
        report = self.audit(self.write(self.set_as_conversations()))
        self.assertNotIn('screens', report['config'])
        self.assertNotIn('person_name_messages', report['splits']['train'])
        self.assertNotIn('person_name_screened_messages', report['splits']['train'])
        self.assertNotIn('PERSON_NAME_CANDIDATE', report['summary']['by_code'])

    def test_unknown_screen_is_a_configuration_error(self):
        from rai_sft_qa.audit import AuditConfigError
        with self.assertRaises(AuditConfigError):
            self.audit(self.write(self.set_as_conversations()), screens=('iban',))

    def run_cli(self, *args):
        return subprocess.run([sys.executable, '-B', '-m', 'rai_sft_qa', *args], cwd=ROOT, capture_output=True,
                              text=True)

    def test_cli(self):
        path = self.write(self.set_as_conversations())
        ok = self.run_cli(str(path), '--screen', 'person-names')
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertIn('PERSON_NAME_CANDIDATE', json.loads(ok.stdout)['summary']['by_code'])
        self.assertEqual(self.run_cli(str(path), '--screen', 'person-names', '--fail-on-warning').returncode, 1)
        bad = self.run_cli(str(self.root / 'missing.jsonl'), '--screen', 'nope')
        self.assertEqual(bad.returncode, 2)
        self.assertIn('invalid choice', bad.stderr)
        self.assertEqual(bad.stdout, '')


if __name__ == '__main__':
    unittest.main()
