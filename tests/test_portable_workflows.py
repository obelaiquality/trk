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

    def test_opencode_project(self):
        project = self.home / "project"
        target = project / ".opencode/skills"
        self.invoke(sys.executable, ROOT / "plugins/build.py", "--opencode", target)
        self.assertFalse((project / "opencode.json").exists())
        for source in SKILLS.glob("*/SKILL.md"):
            self.assertEqual(source.read_bytes(), (target / source.relative_to(SKILLS)).read_bytes())

    def test_local_package(self):
        self.invoke(sys.executable, ROOT / "plugins/build.py", self.market)
        plugin = self.market / "plugins/trk"
        manifest = json.loads((plugin / ".codex-plugin/plugin.json").read_text())
        self.assertEqual(manifest["skills"], "./skills/")
        self.assertEqual(manifest["name"], "trk")
        self.assertEqual({str(p.relative_to(plugin)) for p in plugin.rglob("*") if p.is_file()},
                         {"LICENSE", ".codex-plugin/plugin.json"} |
                         {str(p.relative_to(ROOT)) for p in SKILLS.glob("*/SKILL.md")})
        for source in SKILLS.glob("*/SKILL.md"):
            self.assertEqual(source.read_bytes(), (plugin / source.relative_to(ROOT)).read_bytes())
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
        for source in SKILLS.glob("*/SKILL.md"):
            self.assertEqual(source.read_bytes(), (installed / source.relative_to(ROOT)).read_bytes())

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
