"""Exercise the standalone skill copy and the CLI example in a temporary board."""
from pathlib import Path
import json
import re
import shlex
import shutil
import tempfile
import unittest

from tests.test_checks import Base

ROOT = Path(__file__).resolve().parents[1]


class PortableSkill(unittest.TestCase):
    def test_installation_keeps_all_workflows_reachable(self):
        with tempfile.TemporaryDirectory() as folder:
            skill = Path(folder) / 'trk-work'
            shutil.copytree(ROOT / 'skills/trk-work', skill)
            pending = [skill / 'SKILL.md']
            visited, workflows = set(), set()
            while pending:
                page = pending.pop().resolve()
                self.assertTrue(page.is_relative_to(skill.resolve()), page)
                if page in visited:
                    continue
                visited.add(page)
                body = page.read_text(encoding='utf-8')
                workflows.update(re.findall(r'^## (\w+)$', body, re.M))
                for link in re.findall(r'\]\(([^)#]+\.md)(?:#[^)]*)?\)', body):
                    if '://' not in link:
                        pending.append(page.parent / link)
            original = {p.parent.name for p in (ROOT / '.claude/skills').glob('*/SKILL.md')}
            self.assertFalse(original - workflows, sorted(original - workflows))


class PortableExample(Base):
    def test_worker_skill_claims_and_reads_a_brief_with_usable_guarded_commands(self):
        page = ROOT / 'skills/trk-work/SKILL.md'
        sample = re.search(r'```sh\n(trk claim .*?)\n```', page.read_text(encoding='utf-8'), re.S)
        self.assertIsNotNone(sample)
        replies = {}
        lines = sample[1].splitlines()
        for i, line in enumerate(lines):
            self.assertEqual(line.endswith(' &&'), i < len(lines) - 1)
            exe, cmd, *args = shlex.split(line.removesuffix(' &&'))
            self.assertEqual(exe, 'trk')
            self.assertIn(cmd, ('claim', 'inbox', 'brief'))
            replies[cmd] = self.ok(cmd, *('1' if arg == '12' else arg for arg in args))
        self.assertEqual(list(replies), ['claim', 'inbox', 'brief'])
        brief = json.loads(replies['brief'])
        self.assertEqual(brief['claim']['holder'], 'iris')
        for line in brief['commands']:
            self.assertIn(' iris ', line)
            self.assertIn('--if-event ' + brief['revision'], line)
        note, = [line for line in brief['commands'] if ' event ' in line]
        args = shlex.split(note)
        self.ok(*args[args.index('event'):])
        self.assertEqual(self.q("select actor from events where ws_id=1 order by id desc limit 1")[0]['actor'], 'iris')

    def test_skill_records_a_first_reference(self):
        page = ROOT / 'skills/trk-work/references/review.md'
        example = next(line for line in page.read_text(encoding='utf-8').splitlines()
                       if line.startswith('trk check '))
        _, _, _, ref, *fields = shlex.split(example)
        # The sample board uses code_host for the source named code in the skill.
        self.ok('check', '1', ref, *('source=code_host' if f == 'source=code' else f for f in fields))
        self.assertEqual(self.q('select ref,kind,source from refs where ws_id=1'),
                         [{'ref': ref, 'kind': 'change', 'source': 'code_host'}])

    def test_review_saves_direct_check_and_leaves_implementation_open(self):
        doc = (ROOT / 'docs/AGENT-INTEGRATIONS.md').read_text(encoding='utf-8')
        block = re.search(r'<!-- portable-review -->\s*```sh\n(.*?)\n```', doc, re.S)
        self.assertIsNotNone(block)
        for line in block[1].splitlines():
            exe, command, *args = shlex.split(line)
            self.assertEqual(exe, 'trk')
            self.assertIn(command, {'check', 'set', 'show', 'q'})
            self.ok(command, *args)
        self.assertEqual(self.q('select ref,state from refs where ws_id=1'),
                         [{'ref': 'PR-17', 'state': 'in_review'}])
        row = self.q('select status,next_step from workstreams where id=1')[0]
        self.assertEqual(row['status'], 'in_progress')
        self.assertIn('PR-17', row['next_step'])
