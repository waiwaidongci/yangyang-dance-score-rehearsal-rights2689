from pathlib import Path
import json
import unittest

from service import policy


class NotationRights(unittest.TestCase):
    def setUp(self):
        fixture = json.loads((Path(__file__).parents[1] / 'fixtures/inputs.json').read_text())
        self.rows = [policy.validate(row) for row in fixture['rows'][:-1]]
        self.invalid = fixture['rows'][-1]
        self.fields = fixture['query']

    def result(self, **changes):
        return policy.decide(self.rows, policy.query(self.fields | changes))

    def test_reverse_then_forward_blocks(self):
        blocks = self.result()['blocks']
        self.assertEqual([(block['mapped_first'], block['mapped_last']) for block in blocks], [(72, 69), (44, 41)])

    def test_partial_troupe_scope_gets_no_partial_citation(self):
        self.assertEqual(self.result(troupe='羽林')['citations'], [])

    def test_second_group_can_ask_only_about_landing(self):
        self.assertEqual(self.result(troupe='羽林', last=20)['used'], ['arch-r3', 'land-lic'])

    def test_followup_uses_prior_counts(self):
        prior = self.result()['previous']
        self.fields = {'previous': prior, 'day': 250, 'troupe': '湖镜'}
        self.assertEqual(self.result(first=21)['blocks'][0]['edition'], 1)

    def test_ambiguous_mapping(self):
        self.rows.append(self.rows[0] | {'id': 'conflict'})
        self.assertEqual(self.result()['status'], 'withhold')

    def test_expired_inherited_license(self):
        self.assertEqual(self.result(day=261)['blocks'], [])

    def test_boundary_day_inclusive(self):
        self.assertEqual(self.result(day=260)['through'], 260)

    def test_renewal_tracks_the_binding_ancestor(self):
        self.assertEqual(self.result()['renew_first'], ['wing-lic'])
        self.assertEqual(self.result()['counts_by_edition'], {'1': 4, '2': 4})

    def test_non_inheritable_license(self):
        self.rows[2]['inherit'] = False
        self.assertEqual(self.result()['status'], 'withhold')

    def test_explicit_rejection_blocks_parent(self):
        self.rows.append(self.rows[2] | {'edition': 3, 'first': 21, 'last': 22, 'id': 'hold', 'granted': False})
        self.assertEqual(self.result()['used'], [])

    def test_invalid_parent(self):
        with self.assertRaises(ValueError):
            policy.validate(self.invalid)

    def test_bounded_length(self):
        with self.assertRaises(ValueError):
            self.result(first=1, last=129)
