from copy import deepcopy

from tests.fixture import BoothTest, scenario


class ProgramTests(BoothTest):
    def save(self, fragments, revision='R0'):
        return self.desk('/draft', data={'cue': 'C', 'revision': revision, 'fragments': fragments})

    def proof(self, revision='R0'):
        return self.desk('/proof', query={'cue': 'C', 'revision': revision})

    def issue(self, revision='R0'):
        return self.post('/release', entries=[{'cue': 'C', 'revision': revision}])

    def test_equal_text_distinct_fragments(self):
        fragments = [{'fragment': 'later', 'order': 10, 'text': '稍候'},
                     {'fragment': 'earlier', 'order': 2, 'text': '稍候'}]
        proof = self.save(fragments)
        package = self.issue()
        expected = [fragments[1], fragments[0]]
        actual = proof['fragments']
        self.assertEqual(actual, expected)
        self.assertEqual(package['revisions'][0]['fragments'], expected)
        self.post('/load', issue=package['manifest']['issue'])
        self.step('N1')
        self.step('N2')
        frozen = package['revisions'][0]['frozen']
        rows = self.assert_projection([('earlier', '稍候', frozen), ('later', '稍候', frozen)])
        scenario('V1', fragments, expected, actual, ['earlier', 'later'],
                 [row['fragment'] for row in rows],
                 ['draft/proof.py', 'release/freeze.py', 'screen/present.py'],
                 '按 2、10 的整数顺序手排，同文两片各出画一次')

    def test_proof_numeric_order(self):
        fragments = [{'fragment': key, 'order': order, 'text': key}
                     for key, order in [('ten', 10), ('two', 2), ('zero', 0), ('before', -1)]]
        self.save(fragments)
        self.assertEqual([part['order'] for part in self.proof()['fragments']], [-1, 0, 2, 10])
        self.assertEqual([part['fragment'] for part in self.issue()['revisions'][0]['fragments']],
                         ['before', 'zero', 'two', 'ten'])

    def test_freeze_after_edit(self):
        original = [{'fragment': 'A', 'order': 2, 'text': '原稿'}]
        self.save(original)
        package = self.issue()
        changed = [{'fragment': 'A', 'order': 2, 'text': '修订'}]
        self.save(changed)
        self.save(changed, 'R1')
        self.assertNotEqual(self.issue('R1')['manifest']['issue'], package['manifest']['issue'])
        retrieved = self.desk('/release', query={'issue': package['manifest']['issue']})
        self.assertEqual(retrieved, package)
        self.post('/load', issue=package['manifest']['issue'])
        self.assertEqual(self.step('N1')['display']['text'], '原稿')

    def test_reinit_preserves_edit(self):
        package = self.seed()
        self.post('/load', issue=package['manifest']['issue'])
        shown = self.step('N1')
        edited = self.save([{'fragment': 'A', 'order': 2, 'text': '人工校正'}])
        self.reopen()
        self.assertEqual(self.seed(), package)
        self.assertEqual(self.proof(), edited)
        self.assertEqual(self.status('N1'), shown)
        self.assertEqual(self.snapshot()['displays'], [shown['display']])

    def test_bad_order(self):
        legal = self.save([{'fragment': 'A', 'order': 2, 'text': '请'}])
        previous = self.issue()
        bad = [{'fragment': 'A', 'order': 2, 'text': '请'}, {'fragment': 'B', 'order': 2, 'text': '走'}]
        self.assert_problem(400, 'duplicate_fragment_order', self.save, bad)
        self.assert_problem(400, 'duplicate_fragment_order', self.save, bad, 'BAD')
        self.assertEqual(self.proof(), legal)
        self.assert_problem(404, 'revision_not_found', self.issue, 'BAD')
        self.assertEqual(self.desk('/release', query={'issue': previous['manifest']['issue']}), previous)

    def test_invalid_forms(self):
        for fragments, code in [
            ([], 'missing_fragments'),
            ([{'fragment': 'A', 'order': 2}], 'missing_fragment_fields'),
            ([{'fragment': 'A', 'order': 2, 'text': '  '}], 'empty_text'),
            ([{'fragment': 'A', 'order': True, 'text': '甲'}], 'invalid_fragment_order'),
            ([{'fragment': 'A', 'order': '2', 'text': '甲'}], 'invalid_fragment_order'),
            ([{'fragment': 'A', 'order': 2, 'text': '甲'},
              {'fragment': 'A', 'order': 3, 'text': '乙'}], 'duplicate_fragment'),
        ]:
            with self.subTest(fragments=fragments):
                self.assert_problem(400, code, self.save, fragments)
        self.assert_problem(404, 'revision_not_found', self.proof)

    def test_incomplete_install(self):
        package = self.seed()
        first = self.post('/load', issue=package['manifest']['issue'])
        newer = self.issue('R1')
        broken = deepcopy(newer)
        broken['revisions'][0]['fragments'].pop()
        self.assert_problem(400, 'invalid_frozen_revision', self.screen, '/load',
                            data={'session': self.session, 'package': broken})
        self.assertEqual(self.desk('/installed', query={'session': self.session}), first)
        self.assertEqual(self.screen('/installed', query={'session': self.session}), first)
        self.assertEqual(self.step('N1')['display']['frozen'], first['entries'][0]['frozen'])
        self.assertEqual(self.post('/load', issue=package['manifest']['issue']), first)
        self.assertEqual(self.step('N2')['display']['text'], '左转')
        second = self.post('/load', issue=newer['manifest']['issue'])
        self.assertEqual(second['installation'], first['installation'] + 1)
        self.assertEqual(self.step('N3')['display']['sequence'], 3)
        self.assertEqual(self.screen('/installed', query={'session': self.session}), second)
