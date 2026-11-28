from tests.fixture import BoothTest, scenario


class CloseoutTests(BoothTest):
    def test_seal_after_reconciliation(self):
        origins = self.prepare()
        self.assert_problem(409, 'session_not_finished', self.post, '/seal', operation='HAND')
        target = self.freeze('R1')
        self.step('N1')
        self.step('N2')
        self.correct(target)
        self.step('N3')
        self.step('K1', 'K')
        self.step('K2', 'K')
        self.controls.discard_reply('/present', 'END')
        self.assertEqual(self.step('END')['status'], 'pending')
        self.assertTrue(self.snapshot()['finished'])
        self.assert_problem(409, 'results_pending', self.post, '/seal', operation='HAND')
        self.assert_problem(404, 'closeout_not_found', self.desk, '/closeout', query={'number': 'unknown'})
        self.assertEqual(self.status('END')['display']['text'], self.notice)
        sealed = self.post('/seal', operation='HAND')
        ledger = sealed['ledger']['entries']
        self.assertEqual([row['sequence'] for row in ledger], [1, 2, 3, 4, 5, 6])
        self.assertEqual([row['text'] for row in ledger], ['请', '左转', '进厅', '灯光', '放映', self.notice])
        self.assertEqual(ledger[-1]['origin'], {
            'kind': 'supplement', 'frozen': origins['C'], 'revision': 'R0',
            'correction': 'E', 'corrected_frozen': target,
        })
        self.assertEqual(sealed['first']['operation'], 'HAND')
        self.reopen()
        self.assertEqual(self.post('/seal', operation='HAND'), sealed)
        self.assertEqual(self.post('/seal', operation='ANOTHER'), sealed)
        self.assertEqual(self.desk('/closeout', query={'number': sealed['number']}), sealed)
        self.assert_problem(409, 'session_sealed', self.step, 'AFTER')
        self.assertEqual(self.step('END')['display']['sequence'], 6)

    def test_mixed_revision_origin(self):
        origins = self.prepare()
        newer = self.freeze('R1')
        self.step('N1')
        self.correct(newer)
        self.step('N2')
        self.step('N3')
        self.step('K1', 'K')
        self.step('K2', 'K')
        rows = self.assert_projection([
            ('A', '请', origins['C']), ('B', '右转', newer), ('D', '到蓝厅', newer),
            ('F', '灯光', origins['K']), ('G', '放映', origins['K']),
        ])
        sealed = self.post('/seal', operation='HAND')
        self.reopen()
        retrieved = self.desk('/closeout', query={'number': sealed['number']})
        self.assertEqual(retrieved, sealed)
        entries = retrieved['ledger']['entries']
        actual = [row['frozen'] for row in rows]
        expected = [origins['C'], newer, newer, origins['K'], origins['K']]
        copied = [row['origin']['frozen'] for row in entries]
        self.assertEqual(actual, expected)
        self.assertEqual(copied, expected)
        self.assertEqual([row['origin']['revision'] for row in entries], ['R0', 'R1', 'R1', 'R0', 'R0'])
        self.assertEqual([{key: row[key] for key in rows[0]} for row in entries], rows)
        scenario('V8.mixed_revision_origin', {'original': origins, 'replacement': newer},
                 expected, actual, expected, copied,
                 ['screen/history.py', 'closeout/reconcile.py', 'closeout/provenance.py', 'closeout/seal.py'],
                 '按实显动作脚本独立列出旧首片、新尾片及未改条的冻结出处')
