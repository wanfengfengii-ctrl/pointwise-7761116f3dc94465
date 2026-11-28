from concurrent.futures import ThreadPoolExecutor

from tests.fixture import BoothTest, scenario


class ShowTests(BoothTest):
    def test_normal_play(self):
        origins = self.prepare()
        first = self.step('K1', 'K')
        second = self.step('K2', 'K')
        records = self.assert_projection([('F', '灯光', origins['K']), ('G', '放映', origins['K'])])
        self.assertEqual([first['display'], second['display']], records)
        self.assertEqual(self.screen('/audience', query={'session': self.session}), records[1])
        self.assertEqual(self.screen('/audience', query={'session': self.session, 'sequence': 1}), records[0])

    def test_invalid_action(self):
        self.prepare()
        self.assert_problem(404, 'cue_not_installed', self.step, 'X', 'unknown')
        self.assert_problem(404, 'installation_not_confirmed', self.desk, '/next',
                            data={'session': 'other', 'cue': 'C', 'operation': 'X'})
        self.assert_problem(404, 'display_not_found', self.screen, '/audience', query={'session': self.session})
        self.assert_problem(404, 'session_not_installed', self.screen, '/audience', query={'session': 'other'})
        command = {
            'session': self.session, 'cue': 'C', 'operation': 'bad', 'kind': 'fragment',
            'position': 1, 'generation': 0, 'fragment': 'B',
        }
        installed = self.snapshot()['confirmed']
        command.update(issue=installed['issue'], installation=installed['installation'],
                       frozen=installed['entries'][0]['frozen'])
        result = self.screen('/present', data=command)['outcome']
        self.assertEqual((result['status'], result['error']), ('rejected', 'stale_display'))
        self.assertEqual(self.assert_projection([]), [])
        self.assert_problem(404, 'operation_not_found', self.status, 'X')

    def test_reissue_after_reply_loss(self):
        origins = self.prepare()
        self.controls.discard_reply('/present', 'N1')
        self.assertEqual(self.step('N1')['status'], 'pending')
        before = self.screen('/receipt', query={'session': self.session, 'operation': 'N1'})['outcome']
        self.reopen()
        self.assertEqual(self.step('N1'), before)
        self.assertEqual(self.status('N1'), before)
        self.assertEqual(before['first']['sequence'], 1)
        self.assert_projection([('A', '请', origins['C'])])

    def test_same_number_different_input(self):
        origins = self.prepare()
        self.controls.discard_reply('/present', 'N1')
        self.assertEqual(self.step('N1')['status'], 'pending')
        receipt = self.status('N1')
        self.assertEqual(receipt['status'], 'applied')
        self.assert_problem(409, 'operation_mismatch', self.step, 'N1', 'K')
        self.assertEqual(self.step('N1'), receipt)
        self.assert_projection([('A', '请', origins['C'])])

    def test_correction_continues_prefix(self):
        origins = self.prepare()
        new = self.freeze('R1')
        self.step('N1')
        result = self.correct(new)
        self.assertEqual((result['decision'], result['prefix_sequences']), ('splice', [1]))
        self.assertIsNone(result['first']['sequence'])
        self.step('N2')
        self.step('N3')
        records = self.assert_projection([('A', '请', origins['C']), ('B', '右转', new), ('D', '到蓝厅', new)])
        self.assertEqual(self.correct(new), result)
        self.assertEqual(self.status('E'), result)
        self.assert_problem(409, 'cue_finished', self.step, 'N4')
        scenario('V6', {'prefix': ['A', '请'], 'replacement': new}, 'splice', result['decision'],
                 ['请', '右转', '到蓝厅'], [row['text'] for row in records],
                 ['screen/correction.py', 'desk/corrections.py', 'screen/present.py'],
                 '已显 A 的身份和文字相同，续播新稿第二、三片')

    def test_no_remaining_tail(self):
        origins = self.prepare()
        new = self.freeze('R3')
        self.step('N1')
        result = self.correct(new)
        self.assertEqual(result['decision'], 'splice')
        self.assert_problem(409, 'cue_finished', self.step, 'N2')
        self.step('K1', 'K')
        self.step('K2', 'K')
        self.assertTrue(self.snapshot()['finished'])
        records = self.assert_projection([('A', '请', origins['C']), ('F', '灯光', origins['K']),
                                          ('G', '放映', origins['K'])])
        self.assertEqual([row['frozen'] for row in records if row['cue'] == 'C'], [origins['C']])

    def test_correction_after_conflict(self):
        origins = self.prepare()
        new = self.freeze('R1')
        self.step('N1')
        self.step('N2')
        result = self.correct(new)
        self.assertEqual((result['decision'], result['prefix_sequences']), ('supplement', [1, 2]))
        self.step('N3')
        appended = self.step('N4')
        self.assertEqual(appended['display']['correction'], 'E')
        self.assertEqual(self.step('N4'), appended)
        self.assert_problem(409, 'cue_finished', self.step, 'N5')
        records = self.assert_projection([
            ('A', '请', origins['C']), ('B', '左转', origins['C']), ('C', '进厅', origins['C']),
            ('E', self.notice, origins['C']),
        ])
        scenario('V7', {'prefix': ['请', '左转'], 'replacement': new}, 'supplement', result['decision'],
                 ['请', '左转', '进厅', self.notice], [row['text'] for row in records],
                 ['screen/correction.py', 'screen/playback.py', 'screen/present.py'],
                 '旧 B 与新 B 原文冲突，完成原稿后出画一条补句')

    def test_equal_text_different_id(self):
        origins = self.prepare()
        new = self.freeze('R2')
        self.step('N1')
        result = self.correct(new)
        self.assertEqual((result['decision'], result['prefix_sequences']), ('supplement', [1]))
        for operation in ('N2', 'N3', 'N4'):
            self.step(operation)
        self.assert_projection([
            ('A', '请', origins['C']), ('B', '左转', origins['C']), ('C', '进厅', origins['C']),
            ('E', self.notice, origins['C']),
        ])

    def test_correction_receipt_loss(self):
        origins = self.prepare()
        new = self.freeze('R1')
        self.step('N1')
        self.step('N2')
        self.controls.discard_reply('/correct', 'E')
        self.controls.discard_reply('/receipt', 'E')
        self.assertEqual(self.correct(new)['status'], 'pending')
        self.assertEqual(self.status('E')['status'], 'pending')
        self.reopen()
        recovered = self.correct(new)
        self.assertEqual(recovered['decision'], 'supplement')
        self.assertEqual(self.status('E'), recovered)
        self.assert_problem(409, 'operation_mismatch', self.correct, new, text='另一个说法')
        self.step('N3')
        self.step('N4')
        self.assert_projection([
            ('A', '请', origins['C']), ('B', '左转', origins['C']), ('C', '进厅', origins['C']),
            ('E', self.notice, origins['C']),
        ])

    def test_display_wins_with_lost_receipt(self):
        origins = self.prepare()
        new = self.freeze('R1')
        self.step('N1')
        self.controls.discard_reply('/present', 'N2')
        self.assertEqual(self.step('N2')['status'], 'pending')
        self.assertEqual(self.screen('/audience', query={'session': self.session})['text'], '左转')
        self.controls.discard_reply('/correct', 'E')
        self.assertEqual(self.correct(new)['status'], 'pending')
        self.reopen()
        decision = self.status('E')
        self.assertEqual((decision['decision'], decision['prefix_sequences']), ('supplement', [1, 2]))
        self.assertEqual(self.step('N2')['first']['sequence'], 2)
        self.assertEqual(self.correct(new), decision)
        self.step('N3')
        self.step('N4')
        self.step('K1', 'K')
        self.step('K2', 'K')
        rows = self.assert_projection([
            ('A', '请', origins['C']), ('B', '左转', origins['C']), ('C', '进厅', origins['C']),
            ('E', self.notice, origins['C']), ('F', '灯光', origins['K']), ('G', '放映', origins['K']),
        ])
        sealed = self.post('/seal', operation='H1')
        self.assertEqual([{key: row[key] for key in rows[0]} for row in sealed['ledger']['entries']], rows)
        self.assertEqual(sealed['ledger']['entries'][3]['origin']['corrected_frozen'], new)

    def test_correction_wins_over_delayed_display(self):
        origins = self.prepare()
        new = self.freeze('R1')
        self.step('N1')
        arrived, resume = self.controls.pause_request('/present', 'OLD')
        with ThreadPoolExecutor(max_workers=1) as worker:
            delayed = worker.submit(self.step, 'OLD')
            try:
                self.assertTrue(arrived.wait(4), 'old display did not reach screen')
                self.controls.discard_reply('/correct', 'E')
                self.assertEqual(self.correct(new)['status'], 'pending')
                self.assert_problem(409, 'correction_pending', self.step, 'WAIT')
                self.assertEqual(self.step('K1', 'K')['display']['text'], '灯光')
            finally:
                resume.set()
            self.assert_problem(409, 'stale_display', delayed.result, timeout=5)
        self.reopen()
        decision = self.status('E')
        self.assertEqual((decision['decision'], decision['prefix_sequences']), ('splice', [1]))
        self.assertEqual(self.status('OLD')['status'], 'rejected')
        self.assertEqual(self.correct(new), decision)
        self.assert_problem(409, 'operation_mismatch', self.correct, new, text='不同短句')
        self.step('N2')
        self.step('N3')
        self.step('K2', 'K')
        rows = self.assert_projection([
            ('A', '请', origins['C']), ('F', '灯光', origins['K']), ('B', '右转', new),
            ('D', '到蓝厅', new), ('G', '放映', origins['K']),
        ])
        self.assertEqual([row['frozen'] for row in self.post('/seal', operation='H1')['ledger']['entries']],
                         [row['frozen'] for row in rows])
