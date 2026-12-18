"""Opt-in stages refine the existing queue. Only synthetic rows are used."""
import json
from tests.test_checks import Base


class StageTests(Base):
    def row(self):
        return json.loads(self.ok('show', '1', '--json'))['workstream']

    def test_ready_and_holds(self):
        self.assertIsNone(self.row()['stage'])
        for stage in ('ready', 'developing'):
            self.ok('set', '1', 'stage=' + stage)
            self.assertIn(1, [r['id'] for r in self.view('ready')])
            self.assertEqual(self.row()['status'], 'in_progress')
            for hold in ('integration', 'playtest', 'decision'):
                self.refuse('waiting_on', 'set', '1', 'stage=' + hold)
                self.ok('set', '1', 'stage=' + hold, 'waiting_on=QA')
                self.assertNotIn(1, [r['id'] for r in self.view('ready')])
                self.assertEqual(self.row()['status'], 'waiting')
                self.assertEqual([1], [r['id'] for r in json.loads(self.ok('ls', '--stage', hold, '--json'))])
                self.refuse('waiting_on', 'set', '1', 'waiting_on=')
                self.ok('set', '1', 'stage=' + stage)
                self.assertIsNone(self.row()['waiting_on'])

    def test_legacy_and_conflicts(self):
        self.ok('add', 'ws', 'New', 'stage=decision', 'waiting_on=Reviewer')
        self.assertIn('decision', self.ok('ls'))
        self.refuse('stage', 'set', '1', 'stage=bad')
        self.refuse('status', 'set', '1', 'stage=ready', 'status=waiting')
        self.ok('set', '1', 'stage=developing')
        self.ok('set', '1', 'status=blocked')
        self.assertIsNone(self.row()['stage'])
        self.ok('set', '2', 'status=done')

    def test_done_needs_criteria_and_receipt(self):
        self.refuse('outcome', 'add', 'ws', 'No proof', 'stage=verified')
        self.ok('set', '1', 'stage=ready', 'outcome=Replay restores progress')
        self.refuse('status_reason', 'set', '1', 'status=done')
        self.refuse('status_reason', 'set', '1', 'stage=verified', 'status_reason= ')
        self.assertEqual('ready', self.row()['stage'])
        self.ok('set', '1', 'stage=verified', 'status_reason=Passed on candidate 4')
        self.assertEqual('done', self.row()['status'])
        self.assertTrue(self.row()['closed_on'])
        self.refuse('outcome', 'set', '1', 'outcome=')
        self.ok('set', '1', 'stage=developing')
        self.assertIsNone(self.row()['closed_on'])
        self.refuse('status_reason', 'set', '1', 'stage=verified')

    def test_configured_proof_still_required(self):
        self.config(done_needs_proof=True)
        self.refuse('done_needs_proof', 'set', '1', 'stage=verified', 'outcome=Test', 'status_reason=claim')

    def test_validation_alias_and_board_profiles(self):
        from trk import cli
        self.ok('set', '1', 'stage=validation', 'waiting_on=QA')
        before = self.row()
        self.assertEqual('playtest', before['stage'])
        self.assertIn('Awaiting validation', self.ok('ls', '--stage', 'validation'))
        self.assertIn('Awaiting validation', self.ok('show', '1'))
        self.config(stage_profile='game')
        self.assertIn('Awaiting playtest', self.ok('ls', '--stage', 'playtest'))
        self.config(stage_labels={'validation': 'QA sign-off', 'integration': 'PR review'})
        self.assertIn('QA sign-off', self.ok('show', '1'))
        db = cli.connect()
        try:
            labels = cli.api_board(db)['config']['stage_labels']
            self.assertEqual('QA sign-off', labels['playtest'])
            self.assertEqual('PR review', labels['integration'])
        finally:
            db.close()
        self.assertEqual(before, self.row())
        self.assertNotIn(1, [r['id'] for r in self.view('ready')])
        self.refuse('outcome', 'set', '1', 'stage=verified')

    def test_invalid_stage_labels(self):
        for bad in ([], {'invalid':'QA'}, {'decision':'  '}, {'ready':'verified'},
                    {'ready':False}, {'decision':'A\nB'}, {'validation':'QA', 'playtest':'Test'}):
            self.config(stage_labels=bad)
            self.refuse('stage_labels', 'ls')
        self.config(stage_profile='other')
        self.refuse('stage_profile', 'ls')

    def test_proof_cannot_override_a_required_review(self):
        from trk import cli
        self.config(done_needs_proof=True)
        self.ok('add', 'approval', '1', 'type=owner', 'approver=Alex', 'item=Acceptance')
        self.ok('check', '1', 'PR-1', 'state=merged', 'via=read changes', 'source=code_host', 'kind=change')
        # Inject the parsed policy to isolate enforcement from config parsing on older clients.
        cli.config()['done_needs_approvals'] = ['owner']
        self.refuse('done_needs_approvals', 'set', '1', 'status=done')
        self.assertEqual('in_progress', self.row()['status'])

    def test_scoped_required_reviews(self):
        self.config(done_needs_approvals=['owner'], done_needs_proof=True)
        self.ok('set', '1', 'stage=validation', 'waiting_on=QA', 'outcome=Retry works')
        self.ok('add', 'approval', '1', 'type=owner', 'approver=Alex', 'status=approved')
        self.ok('add', 'approval', '1', 'type=owner', 'approver=Sam')
        self.ok('add', 'approval', '1', 'type=finance', 'approver=Lee')
        finish = ('set', '1', 'stage=verified', 'status_reason=Test report 42')
        self.ok('check', '1', 'PR-1', 'state=merged', 'via=read changes', 'source=code_host', 'kind=change')
        for review in ('pending', 'declined', 'withdrawn'):
            self.ok('set', 'approval:2', 'status=' + review)
            self.refuse('done_needs_approvals', *finish)
            self.assertEqual('playtest', self.row()['stage'])
            self.assertEqual('QA', self.row()['waiting_on'])
        self.ok('set', 'approval:2', 'status=approved')
        self.ok(*finish)
        self.assertEqual('done', self.row()['status'])
        self.refuse('done_needs_proof', 'set', '2', 'status=done')
        self.ok('check', '2', 'PR-2', 'state=merged', 'via=read changes', 'source=code_host', 'kind=change')
        self.ok('set', '2', 'status=done')

    def test_approval_gate_optional_and_validated(self):
        self.config(done_needs_approvals=['unknown'])
        self.refuse('done_needs_approvals', 'ls')
        self.config(done_needs_approvals=['visual'], approval_types=['visual'])
        self.ok('add', 'approval', '1', 'type=visual', 'approver=Alex')
        self.refuse('done_needs_approvals', 'set', '1', 'status=done')
        self.config(approval_types=['visual'])
        self.ok('set', '1', 'status=done')
