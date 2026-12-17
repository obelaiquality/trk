"""Exercise the standalone skill copy and the CLI example in a temporary board."""
from pathlib import Path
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
