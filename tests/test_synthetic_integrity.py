"""Synthetic benchmark integrity pilot tests. Artificial software fixtures only."""
import contextlib
import copy
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pilots import synthetic_integrity as pilot

ROOT = Path(__file__).resolve().parents[1]
SOLUTION = '56 × 100 = 5600.'


def extract(answer):
    r = pilot.extract_reference(answer)
    return r['solution'], r['final_answer'], r['marker'], r['reason']


def units(split, *records, mapping='synthetic-logical-v1'):
    return pilot.build_units('synthetic-test', split, mapping, [{'id': i, **r} for i, r in enumerate(records)])


def questions(split, *texts):
    return units(split, *({'question': t} for t in texts))


def interrupted_after(count):
    return pilot.interrupting({'exact': pilot.METHODS['exact']}, count)


EXACT = {'exact': pilot.METHODS['exact']}


class ExtractionTests(unittest.TestCase):
    def test_lf_and_crlf_give_the_same_solution_without_residual_cr(self):
        lf, crlf = extract(SOLUTION + '\n### 5600'), extract(SOLUTION + '\r\n#### 5600')
        self.assertEqual(lf, (SOLUTION, '5600', '### ', None))
        self.assertEqual(crlf, (SOLUTION, '5600', '#### ', None))

    def test_internal_line_endings_are_preserved(self):
        self.assertEqual(extract('a\r\nb\nc\r\n#### 1')[0], 'a\r\nb\nc')

    def test_only_the_one_separator_before_the_marker_is_removed(self):
        self.assertEqual(extract('a\r\n\r\n#### 1')[0], 'a\r\n')
        self.assertEqual(extract('a\n\n#### 1')[0], 'a\n')
        self.assertEqual(extract('a\r\r\n#### 1')[0], 'a\r')

    def test_lone_cr_is_content_not_a_boundary(self):
        self.assertEqual(extract('a\r#### 1')[3], 'no_valid_marker')
        self.assertEqual(extract('a\n#### 1\r')[1], '1\r')

    def test_marker_must_be_three_or_four_hashes_and_one_ascii_space_at_column_zero(self):
        for line in ('## 1', '##### 1', ' #### 1', '####1', '####\u00a01', '####\t1', 'x #### 1', '####'):
            with self.subTest(line=line):
                self.assertEqual(extract('a\n' + line), (None, None, None, 'no_valid_marker'))

    def test_final_answer_keeps_extra_spaces_and_formatting(self):
        self.assertEqual(extract('a\n####  5.600 lei ')[1], ' 5.600 lei ')

    def test_last_marker_wins_and_multiple_markers_are_flagged(self):
        r = pilot.extract_reference('a\n### 56\nb\n#### 5600')
        self.assertEqual((r['solution'], r['final_answer'], r['flags']), ('a\n### 56\nb', '5600', ['multiple_markers']))
        self.assertEqual(pilot.extract_reference('a\n### 5')['flags'], [])

    def test_only_whitespace_may_follow_the_marker_line(self):
        self.assertEqual(extract('a\r\n#### 1\r\n \u2003\n')[:2], ('a', '1'))
        self.assertEqual(extract('a\n#### 1\nb'), (None, None, '#### ', 'content_after_marker'))
        # U+200B is not Unicode White_Space.
        self.assertEqual(extract('a\n#### 1\n\u200b')[3], 'content_after_marker')

    def test_missing_and_non_string_answers(self):
        self.assertEqual(extract(None)[3], 'missing')
        self.assertEqual(extract(5600)[3], 'invalid_type')

    def test_extraction_failure_keeps_question_and_original_answer(self):
        unit, = units('train', {'question': 'q', 'answer': 'fără marcaj'}, mapping=pilot.NATIVE_MAPPING)
        self.assertEqual(unit['values'], {'question': 'q', 'solution': None, 'final_answer': None})
        self.assertEqual(unit['reasons'], {'question': None, 'solution': 'no_valid_marker', 'final_answer': 'no_valid_marker'})
        self.assertEqual(unit['raw_answer'], 'fără marcaj')

    def test_empty_part_excludes_only_that_field(self):
        empty_final, empty_solution = units('train', {'question': 'q', 'answer': 'a\n#### '},
                                            {'question': 'q', 'answer': '#### 1'}, mapping=pilot.NATIVE_MAPPING)
        self.assertEqual(empty_final['reasons'], {'question': None, 'solution': None, 'final_answer': 'blank'})
        self.assertEqual(empty_solution['reasons'], {'question': None, 'solution': 'blank', 'final_answer': None})


class IdentityTests(unittest.TestCase):
    def test_same_native_id_in_two_splits_is_two_records(self):
        self.assertEqual([u['ref'] for u in questions('train', 'q') + questions('test', 'q')],
                         ['synthetic-test/train/0', 'synthetic-test/test/0'])

    def test_unusable_or_repeated_ids_and_unknown_mapping_are_rejected(self):
        for ids in ([1, 1], [1, '1'], [None], [True]):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                pilot.build_units('d', 'train', 'synthetic-logical-v1', [{'id': i, 'question': 'q'} for i in ids])
        with self.assertRaises(ValueError):
            pilot.build_units('d', 'train', 'unconfirmed', [{'id': 1, 'question': 'q'}])

    def test_one_source_subset_cannot_have_both_roles(self):
        with self.assertRaises(ValueError):
            pilot.compare_scope(questions('train', 'q'), questions('train', 'q'), ['question'])


class ExactComparisonTests(unittest.TestCase):
    def match(self, left, right, field='question'):
        r = pilot.compare_scope(units('test', {field: right}), units('train', {field: left}), [field], EXACT)
        pair = next(p for p in r['pairs'] if p['method'] == 'exact')
        return pair['status'], pair['match']

    def test_no_rewriting_before_exact_equality(self):
        self.assertEqual(self.match('Cât?', 'Cât?'), ('executed', True))
        for left, right in (('Cât?', 'cât?'), ('a b', 'a  b'), ('a', 'a '), ('ș', 's\u0326'), ('ş', 'ș'), ('a\nb', 'a\r\nb')):
            with self.subTest(left=left, right=right):
                self.assertEqual(self.match(left, right), ('executed', False))
        self.assertEqual(self.match('5.600', '5600', 'final_answer'), ('executed', False))

    def test_unusable_values_never_match(self):
        for value in (None, '', ' \n\u00a0\u3000', 5600, True, ['x']):
            with self.subTest(value=value):
                self.assertEqual(self.match(value, value), ('excluded', None))
                self.assertEqual(self.match(value, 'x'), ('excluded', None))
                self.assertEqual(self.match('x', value), ('excluded', None))

    def test_characters_outside_white_space_are_not_blank(self):
        for text in ('\u200b', '\x1c'):  # str.strip() would remove U+001C
            self.assertEqual(self.match(text, text), ('executed', True))

    def test_native_crlf_and_lf_records_match_on_every_field(self):
        train = units('train', {'question': 'q', 'answer': SOLUTION + '\n### 5600'}, mapping=pilot.NATIVE_MAPPING)
        test = units('test', {'question': 'q', 'answer': SOLUTION + '\r\n#### 5600'}, mapping=pilot.NATIVE_MAPPING)
        r = pilot.compare_scope(test, train, pilot.FIELDS, EXACT)
        self.assertEqual({p['field']: p['match'] for p in r['pairs'] if p['method'] == 'exact'},
                         {'question': True, 'solution': True, 'final_answer': True})


class CoverageTests(unittest.TestCase):
    def run_exact(self, evaluation, training, methods=None):
        r = pilot.compare_scope(evaluation, training, ['question'], methods or EXACT)
        summaries = [s for s in r['summaries'] if s['method'] == 'exact']
        coverage = next(c for c in r['coverage'] if c['method'] == 'exact')
        self.assertEqual(coverage['eval']['total'], coverage['eval']['eligible'] + coverage['eval']['excluded']
                         + coverage['eval']['eligibility_unknown'])
        self.assertEqual(coverage['eval']['eligible'],
                         sum(coverage['eval'][k] for k in ('executed', 'partial', 'not_run', 'blocked', 'failed')))
        self.assertEqual(coverage['train']['eligible'],
                         sum(coverage['train'][k] for k in ('ready', 'not_prepared', 'blocked', 'failed')))
        return r, summaries, coverage

    def check(self, summary, status, scope_match, compared, hits):
        self.assertEqual((summary['status'], summary['scope_match'], summary['compared_count'], summary['hit_count']),
                         (status, scope_match, compared, hits))

    def test_complete_nonempty_scope_without_hits_is_false(self):
        r, (s,), c = self.run_exact(questions('test', 'x'), questions('train', 'a', 'b'))
        self.check(s, 'executed', False, 2, 0)
        self.assertEqual((c['status'], r['run_status'], r['interruption']), ('complete', 'completed', None))

    def test_excluded_training_record_limits_the_scope_but_not_the_execution(self):
        _, (s,), c = self.run_exact(questions('test', 'x'), questions('train', 'a', None))
        self.check(s, 'executed', None, 1, 0)
        self.assertEqual(c['status'], 'partial')

    def test_blocked_and_missing_training_records(self):
        training = units('train', {'question': 'a'}, {'question': None}, {'question': 'x', 'blocked': 'prerequisite'})
        r, (s,), c = self.run_exact(questions('test', 'x'), training)
        self.check(s, 'partial', None, 1, 0)
        self.assertEqual(s['reason'], 'training_units_blocked')
        self.assertEqual([p['match'] for p in r['pairs'] if p['method'] == 'exact'], [False, None, None])
        self.assertEqual((c['train']['ready'], c['train']['excluded'], c['train']['blocked']), (1, 1, 1))

    def test_hit_survives_partial_coverage(self):
        _, (s,), c = self.run_exact(questions('test', 'x'), questions('train', 'x', None))
        self.check(s, 'executed', True, 1, 1)
        self.assertEqual(c['status'], 'partial')

    def test_nothing_comparable_is_not_a_negative_result(self):
        _, (s,), c = self.run_exact(questions('test', 'x'), [])
        self.check(s, 'not_run', None, 0, 0)
        self.assertEqual(c['status'], 'empty')
        _, (s,), c = self.run_exact(questions('test', 'x'), questions('train', None))
        self.check(s, 'not_run', None, 0, 0)
        self.assertEqual(c['status'], 'partial')
        _, (s,), _ = self.run_exact(questions('test', 'x'), units('train', {'question': 'x', 'blocked': 'prerequisite'}))
        self.check(s, 'blocked', None, 0, 0)

    def test_ineligible_or_blocked_evaluation_unit(self):
        _, (s,), _ = self.run_exact(questions('test', None), questions('train', 'x'))
        self.check(s, 'excluded', None, 0, 0)
        _, (s,), _ = self.run_exact(units('test', {'question': 'x', 'blocked': 'prerequisite'}), questions('train', 'x'))
        self.check(s, 'blocked', None, 0, 0)

    def test_interruption_after_60_of_100_is_partial_with_a_separate_reason(self):
        r, (s,), c = self.run_exact(questions('test', 'x'), questions('train', *map(str, range(100))), interrupted_after(60))
        self.check(s, 'partial', None, 60, 0)
        self.assertEqual((s['reason'], r['run_status'], r['interruption']['reason']),
                         ('run_interrupted', 'interrupted', 'SyntheticInterruption'))
        states = [p['status'] for p in r['pairs'] if p['method'] == 'exact']
        self.assertEqual([states.count(k) for k in ('executed', 'failed', 'not_run')], [60, 1, 39])
        self.assertEqual((c['status'], c['eval']['partial'], c['eval']['failed']), ('partial', 1, 0))

    def test_hit_before_interruption_is_kept(self):
        _, (s,), _ = self.run_exact(questions('test', 'x'), questions('train', 'x', 'a', 'b'), interrupted_after(1))
        self.check(s, 'partial', True, 1, 1)

    def test_interruption_before_any_result_is_failed(self):
        _, (s,), c = self.run_exact(questions('test', 'x'), questions('train', 'x', 'a'), interrupted_after(0))
        self.check(s, 'failed', None, 0, 0)
        self.assertEqual((c['eval']['partial'], c['eval']['failed']), (0, 1))

    def test_each_unit_gets_one_status_when_the_run_is_interrupted(self):
        _, summaries, c = self.run_exact(questions('test', 'x', 'y', 'z'), questions('train', 'a', 'b'), interrupted_after(3))
        self.assertEqual([s['status'] for s in summaries], ['executed', 'partial', 'not_run'])
        self.assertEqual([s['scope_match'] for s in summaries], [False, None, None])
        self.assertEqual((c['eval']['executed'], c['eval']['partial'], c['eval']['not_run']), (1, 1, 1))

    def test_methods_not_enabled_are_not_run(self):
        r = pilot.compare_scope(questions('test', 'x'), questions('train', 'x'), ['question'], EXACT)
        others = [s for s in r['summaries'] if s['method'] != 'exact']
        self.assertEqual([(s['status'], s['scope_match'], s['reason']) for s in others], [('not_run', None, 'method_disabled')] * 2)

    def test_disabled_method_is_not_run_even_for_ineligible_fields(self):
        """Independent review F-04: execution state and field eligibility are reported separately."""
        for left, right, reasons in ((None, '5600', (None, 'missing')), ('5600', None, ('missing', None)), (5600, ' ', ('blank', 'invalid_type'))):
            r = pilot.compare_scope(units('test', {'final_answer': right}), units('train', {'final_answer': left}), ['final_answer'])
            with self.subTest(left=left, right=right):
                self.assertEqual([(p['method'], p['status'], p['match']) for p in r['pairs']],
                                 [('exact', 'excluded', None), ('normalized', 'not_run', None), ('approximate', 'not_run', None)])
                for p in r['pairs']:
                    self.assertEqual((p['eval_ineligible_reason'], p['train_ineligible_reason']), reasons)
                for s in r['summaries'][1:]:
                    self.assertEqual((s['status'], s['reason'], s['ineligible_reason'], s['compared_count']),
                                     ('not_run', 'final_answer_exact_only', reasons[0], 0))

    def test_disabled_method_coverage_keeps_the_partition(self):
        evaluation = units('test', {'question': 'x'}, {'question': None}, {'question': 'y', 'blocked': 'prerequisite'})
        training = units('train', {'question': 'x'}, {'question': ' '}, {'question': 'y', 'blocked': 'prerequisite'})
        r = pilot.compare_scope(evaluation, training, ['question'], {})
        self.assertEqual({p['status'] for p in r['pairs']} | {s['status'] for s in r['summaries']}, {'not_run'})
        self.assertEqual({p['match'] for p in r['pairs']} | {s['scope_match'] for s in r['summaries']}, {None})
        for c in r['coverage']:
            self.assertEqual(c['disabled_reason'], 'method_disabled')
            self.assertEqual(c['eval'], {'total': 3, 'eligible': 2, 'excluded': 1, 'eligibility_unknown': 0,
                                         'executed': 0, 'partial': 0, 'not_run': 2, 'blocked': 0, 'failed': 0})
            self.assertEqual(c['train'], {'total': 3, 'eligible': 2, 'excluded': 1, 'eligibility_unknown': 0,
                                          'ready': 0, 'not_prepared': 1, 'blocked': 1, 'failed': 0})

    def test_enabled_methods_have_no_disabled_reason(self):
        r = pilot.compare_scope(questions('test', 'x'), questions('train', 'x'), ['question'])
        self.assertEqual([c['disabled_reason'] for c in r['coverage']], [None] * 3)

    def test_counts_keep_records_pairs_and_shared_answers_apart(self):
        same = {'question': 'x', 'final_answer': '1'}
        r = pilot.compare_scope(units('test', same), units('train', same, same, {'question': 'y', 'final_answer': '1'}),
                                ['question', 'final_answer'])
        self.assertEqual(r['match_counts'], {'text_matched_eval_records': 1, 'text_matched_eval_units': 1,
                                             'text_linked_record_pairs': 2, 'shared_final_answer_pairs': 3})


class NormalizationTests(unittest.TestCase):
    def test_nfc_runs_before_cedilla_mapping(self):
        self.assertEqual(pilot.normalize_text('S\u0327i t\u0327ara şţŞŢ'), 'Și țara șțȘȚ')

    def test_exactly_the_enumerated_white_space_is_collapsed_and_trimmed(self):
        listed = [*range(0x09, 0x0E), 0x20, 0x85, 0xA0, 0x1680, *range(0x2000, 0x200B), 0x2028, 0x2029, 0x202F, 0x205F, 0x3000]
        self.assertEqual(sorted(map(ord, pilot.WHITE_SPACE)), listed)
        for c in map(chr, listed):
            self.assertEqual(pilot.normalize_text(f'{c}a{c}{c} b{c}'), 'a b')
        # str.isspace() is true for U+001C..U+001F, but they are not White_Space.
        for c in '\x1c\x1f\u200b\ufeff\u00ad\u180e':
            self.assertEqual(pilot.normalize_text(f'{c}a{c}b'), f'{c}a{c}b')

    def test_meaningful_characters_are_preserved(self):
        for text in ('Kg kg', '5.600', '−5 - 5', '3 × 4 ≠ 3 x 4', 'fata fată față', '„a”?', 'x² ½'):
            self.assertEqual(pilot.normalize_text(text), text)

    def test_final_answers_are_only_compared_exactly(self):
        r = pilot.compare_scope(units('test', {'final_answer': '5 600'}), units('train', {'final_answer': '5  600'}), ['final_answer'])
        self.assertEqual([(p['method'], p['status'], p['match'], p['reason']) for p in r['pairs']],
                         [('exact', 'executed', False, None), ('normalized', 'not_run', None, 'final_answer_exact_only'),
                          ('approximate', 'not_run', None, 'final_answer_exact_only')])


class ApproximateTests(unittest.TestCase):
    def approximate(self, left, right):
        r = pilot.compare_scope(questions('test', right), questions('train', left), ['question'])
        return next(p for p in r['pairs'] if p['method'] == 'approximate')

    def test_threshold_is_inclusive_and_uses_integer_counts(self):
        for left, right, counts, match in (('abcdef', 'abcdeg', (3, 5), True), ('abcde', 'abcdxy', (2, 5), False)):
            p = self.approximate(left, right)
            self.assertEqual(((p['intersection'], p['union']), p['match']), (counts, match))

    def test_score_is_derived_and_never_decides(self):
        p = self.approximate('Cât fac 56 × 100?', 'Calculează produsul dintre 56 și 100.')
        self.assertEqual((p['score'], p['match']), (4 / 46, False))
        match, details = pilot._jaccard(set(range(299)), set(range(499)))
        self.assertEqual((round(details['score'], 2), match), (0.6, False))  # looks like 0.60, is below it

    def test_score_only_for_executed_approximate_pairs(self):
        r = pilot.compare_scope(questions('test', 'abc'), questions('train', 'abc', 'a'), ['question'])
        self.assertEqual([(p['method'], p['train_unit_id'][-1]) for p in r['pairs'] if 'score' in p], [('approximate', '0')])

    def test_repeated_trigrams_count_once(self):
        p = self.approximate('aaaa', 'aaaaaaaa')
        self.assertEqual((p['intersection'], p['union'], p['match']), (1, 1, True))

    def test_short_normalized_text_is_excluded_only_here(self):
        r = pilot.compare_scope(questions('test', ' a  b '), questions('train', 'ab'), ['question'])
        self.assertEqual([(p['method'], p['status'], p['match']) for p in r['pairs']],
                         [('exact', 'executed', False), ('normalized', 'executed', False), ('approximate', 'excluded', None)])
        self.assertEqual(r['pairs'][2]['reason'], 'training:short_text_post_normalization')


class ManualReviewRoutingTests(unittest.TestCase):
    """data-04: retrieval and routing are asserted separately; neither is semantic retrieval."""
    def setUp(self):
        self.case = next(c for c in pilot.load_controls(pilot.FIXTURE.read_bytes()) if c['id'] == 'data-04')

    def test_lexical_retrieval_misses_the_pair(self):
        for label in (self.case['g4_label'], None):  # the designation does not influence retrieval
            r = pilot.run_comparison({**self.case, 'g4_label': label})
            pair = next(p for p in r['pairs'] if p['method'] == 'approximate')
            self.assertEqual((pair['status'], pair['match'], pair['intersection'], pair['union']), ('executed', False, 4, 46))

    def test_designation_routes_to_manual_review_without_retrieval(self):
        self.assertEqual(pilot.run_comparison(self.case)['review_status'], 'pending')
        disabled = {**self.case, 'disabled_methods': list(pilot.CONFIG_IDS)}
        self.assertEqual(pilot.run_comparison(disabled)['review_status'], 'pending')
        undesignated = {k: v for k, v in self.case.items() if k != 'g4_label'}
        self.assertEqual(pilot.run_comparison(undesignated)['review_status'], 'not_requested')
        self.assertEqual(pilot.run_pilot()['technical']['manual_review_queue'], ['data-04'])


class PilotRunTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before = pilot.FIXTURE.read_bytes()
        cls.runs = [subprocess.run([sys.executable, '-B', '-m', 'pilots.synthetic_integrity'], cwd=ROOT, capture_output=True)
                    for _ in range(2)]
        cls.report = json.loads(cls.runs[0].stdout)
        cls.controls = {c['id']: c for c in cls.report['technical']['controls']}

    def test_every_control_passes_and_mandatory_ones_are_present(self):
        self.assertEqual([r.returncode for r in self.runs], [0, 0], self.runs[0].stderr)
        self.assertEqual([c['id'] for c in self.controls.values() if not c['passed']], [])
        self.assertLessEqual({'data-01', 'data-02', 'data-03', 'data-04', *(f'MAP-0{i}' for i in range(1, 8))}, set(self.controls))

    def test_repeated_runs_agree_and_inputs_are_unchanged(self):
        self.assertEqual(self.report['technical'], json.loads(self.runs[1].stdout)['technical'])
        self.assertEqual(pilot.FIXTURE.read_bytes(), self.before)
        self.assertTrue(self.report['run']['inputs_unchanged'])

    def test_shared_answer_is_recorded_without_a_verdict(self):
        c = self.controls['data-02']['observed']
        self.assertEqual(c['technical_categories'], ['shared_final_answer'])
        self.assertEqual(c['fields_not_supplied'], ['solution'])
        self.assertEqual((c['contamination_verdict'], c['review_status'], c['review_outcome']), (None, 'not_requested', None))

    def test_no_control_ever_receives_a_verdict_or_review_outcome(self):
        for c in self.controls.values():
            if c['kind'] == 'comparison':
                self.assertIsNone(c['observed']['contamination_verdict'])
                self.assertIsNone(c['observed']['review_outcome'])


class FixtureContractTests(unittest.TestCase):
    """Independent review F-02: a control that checks nothing must not pass."""
    def setUp(self):
        self.rows = [json.loads(line) for line in pilot.FIXTURE.read_bytes().splitlines()]

    def row(self, control):
        return next(r for r in self.rows if r['id'] == control)

    def run_rows(self, rows):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'controls'
            path.write_text(''.join(json.dumps(r) + '\n' for r in rows), encoding='utf-8')
            return pilot.run_pilot(path)

    def refused(self, control, change, message=''):
        rows = copy.deepcopy(self.rows)
        change(next(r for r in rows if r['id'] == control))
        with self.assertRaisesRegex(pilot.FixtureError, message):
            self.run_rows(rows)

    def test_wrong_expectation_is_reported_as_failed(self):
        for wrong in ([False], [1]):  # 1 == True in Python, but not in the report
            self.row('data-01')['expected']['pairs']['question/exact'] = wrong
            self.assertEqual(self.run_rows(self.rows)['technical']['totals'], {'controls': 32, 'passed': 31, 'failed': 1})

    def test_empty_or_incomplete_expectations_are_refused(self):
        for control in ('data-01', 'MAP-01'):
            for expected in ({}, None, [], 'x', {'unknown': 1}, {'review_status': 'not_requested'}, {'flags': []}):
                with self.subTest(control=control, expected=expected):
                    self.refused(control, lambda c: c.update(expected=expected), 'expected')
            with self.subTest(control=control):
                self.refused(control, lambda c: c.pop('expected'), 'expected')
        for table in ({}, [], {'question/exact': []}, {'question/exact': None}, {'question/exakt': [None]}, {'question': [None]}):
            for name in ('pairs', 'summaries'):
                with self.subTest(name=name, table=table):
                    self.refused('data-01', lambda c: c['expected'].update({name: table}), name)
        self.refused('data-04', lambda c: c['expected'].update(trigram_counts={}), 'trigram_counts')

    def test_malformed_controls_are_refused(self):
        changes = {
            'identifier': [lambda c, v=v: c.update(id=v) for v in (None, '', ' ', 7, 'data 01', ['x'])],
            'synthetic': [lambda c: c.update(synthetic=False), lambda c: c.update(synthetic=1), lambda c: c.pop('synthetic')],
            'kind': [lambda c, v=v: c.update(kind=v) for v in ('other', None, ['comparison'])] + [lambda c: c.pop('kind')],
            'unknown key': [lambda c: c.update(disabled_method=['exact'])],
            'dataset': [lambda c: c.update(dataset='')],
            'mapping': [lambda c: c.update(mapping='other'), lambda c: c.pop('mapping')],
            'training': [lambda c: c.pop('training'), lambda c: c.update(training=[]), lambda c: c['training'].update(split=1),
                         lambda c: c['training'].update(records=[]), lambda c: c['training'].update(records=['x']),
                         lambda c: c['training']['records'][0].update(finalanswer='1'),
                         lambda c: c['training']['records'][0].update(blocked=True)],
            'split': [lambda c: c['evaluation'].update(split='train')],
            'record': [lambda c: c['training']['records'][0].pop('id'),
                       lambda c: c['training']['records'].append(c['training']['records'][0])],
            'disabled_methods': [lambda c, v=v: c.update(disabled_methods=v) for v in ('exact', ['exakt'], [[]])],
            'interrupt_after': [lambda c, v=v: c.update(interrupt_after=v) for v in (-1, True, '1')]
                               + [lambda c: c.update(interrupt_after=1)],  # no expected run_status
        }
        for message, items in changes.items():
            for i, change in enumerate(items):
                with self.subTest(message=message, i=i):
                    self.refused('data-01', change, message)
        for change in (lambda c: c.pop('record'), lambda c: c['record'].pop('answer'), lambda c: c.update(record=[]), lambda c: c.pop('split')):
            self.refused('MAP-01', change, 'record|split')

    def test_missing_repeated_or_absent_controls_are_refused(self):
        self.assertEqual({r['id'] for r in self.rows}, pilot.REQUIRED_CONTROLS)
        for control in ('MAP-04', 'data-02', 'VAL-09'):
            with self.subTest(control=control), self.assertRaisesRegex(pilot.FixtureError, f'missing.*{control}'):
                self.run_rows([r for r in self.rows if r['id'] != control])
        for rows in ([], [*self.rows, self.rows[0]], [*self.rows, 'x']):
            with self.assertRaises(pilot.FixtureError):
                self.run_rows(rows)

    def test_invalid_json_is_an_input_error(self):
        for data in (b'{', b'\xff', b'{"id":1,"id":2}', b'{"id":NaN}', b'{"id":"\\ud800"}'):
            with self.subTest(data=data), self.assertRaises(pilot.FixtureError):
                pilot.load_controls(data)

    def test_all_controls_are_validated_before_any_runs(self):
        self.row('VAL-07')['expected'] = {}
        with mock.patch.object(pilot, 'run_extraction') as executed, self.assertRaises(pilot.FixtureError):
            self.run_rows(self.rows)
        executed.assert_not_called()


class DefectTests(unittest.TestCase):
    """Independent review F-03: a defect is neither a deliberate interruption nor a control mismatch."""
    def run_main(self, error):
        def broken(left, right):
            raise error
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(pilot.METHODS, exact=(pilot.METHODS['exact'][0], broken)), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            return pilot.main(), out.getvalue(), err.getvalue()

    def test_unexpected_error_leaves_the_comparison(self):
        def broken(left, right):
            return 1 / 0
        methods = {'exact': (pilot.METHODS['exact'][0], broken)}
        with self.assertRaises(ZeroDivisionError):
            pilot.compare_scope(questions('test', 'x'), questions('train', 'x'), ['question'], methods)
        with self.assertRaises(ZeroDivisionError):  # also where an interruption is planned
            pilot.compare_scope(questions('test', 'x'), questions('train', 'x'), ['question'], pilot.interrupting(methods, 1))

    def test_defect_exits_3_with_a_traceback_and_no_report(self):
        for error in (ZeroDivisionError('defect'), ValueError('defect')):  # a ValueError is not an input error here
            with self.subTest(error=error):
                code, out, err = self.run_main(error)
                self.assertEqual((code, out), (3, ''))
                self.assertIn('Traceback', err)
                self.assertIn(type(error).__name__, err)

    def test_deliberate_interruption_is_not_a_defect(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(pilot.main(), 0)
        control = next(c for c in json.loads(out.getvalue())['technical']['controls'] if c['id'] == 'INT-01')
        self.assertEqual(control['observed']['interruption']['reason'], 'SyntheticInterruption')


class OutputSafetyTests(unittest.TestCase):
    """Independent review F-01. Every case uses a disposable copy, never the tracked fixture."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for name in ('pilots', 'rai_sft_qa'):
            shutil.copytree(ROOT / name, self.root / name, ignore=shutil.ignore_patterns('__pycache__'))
        self.fixture = self.root / pilot.FIXTURE.relative_to(ROOT)
        self.data = self.fixture.read_bytes()

    def aliases(self):
        yield 'direct', self.fixture
        for name, link in (('hard', os.link), ('symbolic', os.symlink)):
            path = self.root / name
            try:
                link(self.fixture, path)
            except (OSError, NotImplementedError):
                continue
            yield name, path

    def run_copy(self, **streams):
        streams = {'stdout': subprocess.PIPE, 'stderr': subprocess.PIPE, **streams}
        return subprocess.run([sys.executable, '-B', '-m', 'pilots.synthetic_integrity'], cwd=self.root, **streams)

    def test_append_to_the_fixture_is_refused(self):
        for name, path in self.aliases():
            for stream in ('stdout', 'stderr'):
                with self.subTest(alias=name, stream=stream), path.open('ab') as target:
                    done = self.run_copy(**{stream: target})
                    self.assertEqual(done.returncode, 2)
                    self.assertEqual(self.fixture.read_bytes(), self.data)
                    if stream == 'stdout':
                        self.assertIn(b'standard output is the input fixture', done.stderr)
                    else:
                        self.assertEqual(done.stdout, b'')

    def test_truncating_redirection_is_refused_but_the_data_is_already_lost(self):
        with self.fixture.open('wb') as target:
            self.assertEqual(self.run_copy(stdout=target).returncode, 2)
        self.assertEqual(self.fixture.read_bytes(), b'')

    def test_other_files_may_receive_the_output(self):
        target = self.root / 'report'
        with target.open('ab') as stream:
            self.assertEqual(self.run_copy(stdout=stream, stderr=stream).returncode, 0)
        self.assertEqual(json.loads(target.read_bytes())['technical']['totals']['failed'], 0)
        self.assertEqual(self.fixture.read_bytes(), self.data)

    def test_input_changed_while_the_report_is_written_is_not_a_success(self):
        fixture = self.fixture

        class Tee(io.StringIO):  # an alias that cannot be recognized, like `| tee -a FIXTURE`
            def write(self, text):
                with fixture.open('a', encoding='utf-8') as f:
                    f.write(text)
                return super().write(text)

        err = io.StringIO()
        with mock.patch.object(pilot, 'FIXTURE', fixture), contextlib.redirect_stdout(Tee()), contextlib.redirect_stderr(err):
            self.assertEqual(pilot.main(), 2)
        self.assertIn('Input changed', err.getvalue())

    def test_closed_output_is_not_a_success(self):
        err = io.StringIO()
        with mock.patch.object(sys, 'stdout', None), contextlib.redirect_stderr(err):
            self.assertEqual(pilot.main(), 2)
        self.assertIn('closed', err.getvalue())

    @unittest.skipUnless(os.path.exists('/dev/full'), 'needs /dev/full')
    def test_unwritable_output_is_not_a_success(self):
        with open('/dev/full', 'wb') as full:
            done = self.run_copy(stdout=full)
        self.assertEqual(done.returncode, 2)
        self.assertIn(b'could not be written', done.stderr)


if __name__ == '__main__':
    unittest.main()
