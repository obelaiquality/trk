"""Portable agent instructions, a scratch board and an isolated plugin install."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"


class PortableWorkflows(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.market = self.home / "market"
        self.env = dict(PATH=os.environ["PATH"], HOME=str(self.home),
                        CODEX_HOME=str(self.home / "codex"), XDG_CONFIG_HOME=str(self.home / "config"),
                        TRK_DB=str(self.home / "tracker.db"), PYTHONPATH=str(ROOT))
        (self.home / "codex").mkdir()

    def invoke(self, *cmd):
        p = subprocess.run(cmd, cwd=self.home, env=self.env, capture_output=True,
                           text=True, timeout=30)
        self.assertEqual(p.returncode, 0, (cmd, p.stdout, p.stderr))
        return p.stdout

    def test_shared_skills(self):
        expected = {"trk-" + p.parent.name for p in (ROOT / ".claude/skills").glob("*/SKILL.md")}
        expected.update({"trk-work", "trk-check"})
        files = list(SKILLS.glob("*/SKILL.md"))
        self.assertEqual(expected, {p.parent.name for p in files})
        for file in files:
            text = file.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("---\nname: " + file.parent.name + "\ndescription: "))
            self.assertIn("trk doctor --json", text)
            self.assertIn("explicit approval", text)
            self.assertNotRegex(text, r"allowed-tools:|\.claude/|\./bin/|usage-sync|\bAgent\(")

    def assert_workflows(self, target):
        sources = [*SKILLS.glob("*/SKILL.md"), *SKILLS.glob("*/references/*.md")]
        expected = {p.relative_to(SKILLS) for p in sources}
        self.assertEqual({p.relative_to(target) for p in target.rglob("*") if p.is_file()}, expected)
        for rel in expected:
            self.assertEqual((SKILLS / rel).read_bytes(), (target / rel).read_bytes())

    def source_fixture(self):
        src = self.home / "src"
        shutil.copytree(SKILLS, src / "skills")
        shutil.copytree(ROOT / "plugins", src / "plugins")
        shutil.copyfile(ROOT / "LICENSE", src / "LICENSE")
        return src

    def test_only_reviewed_inputs(self):
        src = self.source_fixture()
        script = src / "plugins/build.py"
        extra = src / "skills/trk-local"
        extra.mkdir()
        (extra / "SKILL.md").write_text("private workflow")
        (src / "skills/trk-work/references/local.md").write_text("private notes")
        self.invoke(sys.executable, script, "--opencode", self.home / "clean")
        self.assert_workflows(self.home / "clean")

    def test_linked_inputs_rejected_before_staging(self):
        src = self.source_fixture()
        for rel in ("skills/trk-work/references", "skills/trk-work/SKILL.md",
                    "plugins/trk/.codex-plugin/plugin.json", "LICENSE"):
            with self.subTest(path=rel):
                entry = src / rel
                original = entry.rename(self.home / "outside")
                entry.symlink_to(original, target_is_directory=original.is_dir())
                result = subprocess.run([sys.executable, src / "plugins/build.py", self.market],
                                        cwd=self.home, env=self.env, capture_output=True, text=True)
                entry.unlink()
                original.rename(entry)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("symlink", result.stderr)
                self.assertFalse(self.market.exists())

    def test_opencode_project(self):
        project = self.home / "project"
        target = project / ".opencode/skills"
        self.invoke(sys.executable, ROOT / "plugins/build.py", "--opencode", target)
        self.assertFalse((project / "opencode.json").exists())
        self.assert_workflows(target)

    def test_local_package(self):
        self.invoke(sys.executable, ROOT / "plugins/build.py", self.market)
        plugin = self.market / "plugins/trk"
        manifest = json.loads((plugin / ".codex-plugin/plugin.json").read_text())
        self.assertEqual(manifest["skills"], "./skills/")
        self.assertEqual(manifest["name"], "trk")
        self.assertEqual({p.name for p in plugin.iterdir()}, {"LICENSE", ".codex-plugin", "skills"})
        self.assertEqual(list((plugin / ".codex-plugin").iterdir()), [plugin / ".codex-plugin/plugin.json"])
        self.assert_workflows(plugin / "skills")
        with self.assertRaises(subprocess.CalledProcessError):
            subprocess.run([sys.executable, ROOT / "plugins/build.py", self.market],
                           capture_output=True, check=True)

    @unittest.skipUnless(shutil.which("codex"), "Codex CLI not installed")
    def test_codex_install(self):
        self.invoke(sys.executable, ROOT / "plugins/build.py", self.market)
        self.invoke("codex", "plugin", "marketplace", "add", self.market)
        result = json.loads(self.invoke("codex", "plugin", "add", "trk@trk-local", "--json"))
        installed = Path(result["installedPath"]).resolve()
        self.assertIn(self.home / "codex", installed.parents)
        self.assert_workflows(installed / "skills")

    def test_workflow_commands(self):
        def trk(*args):
            return self.invoke(sys.executable, ROOT / "bin/trk", *args)

        trk("init")
        # Some versions report a missing optional session hook with exit 1.
        doctor = subprocess.run([sys.executable, ROOT / "bin/trk", "doctor", "--json"],
                                cwd=self.home, env=self.env, capture_output=True, text=True)
        self.assertIn(doctor.returncode, (0, 1))
        report = json.loads(doctor.stdout)
        self.assertEqual(report["tracker"]["path"], self.env["TRK_DB"])
        for check in report["checks"]:
            if check["name"] in ("tracker", "schema"):
                self.assertTrue(check["ok"], check)
        trk("add", "ws", "Fix an invented upload issue")
        trk("event", "1", "Unit test passed")
        trk("set", "1", "status=in_progress", "next_step=Check the upload")
        trk("check", "1", "sample", "state=open", "via=Manual read", "source=other", "kind=doc")
        trk("miss", "1", "Upload closed", "truth=Open", "type=wrong_fact", "source=other")
        drafts = self.home / "drafts"
        drafts.mkdir()
        (drafts / "1.md").write_text("Can you check the upload?")
        trk("add", "msg", "1", "to=Alex", "channel=email", "subject=Upload", "body_path=drafts/1.md")
        self.assertIn("draft", trk("show", "1"))
        cmds = set()
        for file in SKILLS.glob("*/SKILL.md"):
            cmds.update(re.findall(r"`trk ([a-z_-]+(?: [a-z_-]+)* --json)`", file.read_text()))
        for cmd in sorted(cmds - {"doctor --json"}):
            with self.subTest(cmd=cmd):
                json.loads(trk(*cmd.split()))
