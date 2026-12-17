"""Work uses bounded, public context from the selected workstream only."""
import shlex
from tests.test_links import Base


class WorkBrief(Base):
    def prompt(self, ws):
        item = self.item(ws, "Verify recovery")
        command = self.ok("work", str(item), "--print")
        return shlex.split(command)[-1]

    def test_brief_includes_action_evidence_and_pending_review(self):
        w = self.ws("Restore import", problem="Retry duplicates rows", outcome="One row per key",
                    next_step="Compare both runs", details="private draft")
        other = self.ws("Other", problem="unrelated issue")
        self.ok("add", "approval", str(w), "type=owner", "approver=Reviewer", "item=Inspect import", "status=pending")
        for name in ("before", "after"):
            self.ok("event", str(w), "![sample](media/%d/%s.png)" % (w, name))
        self.ok("event", str(w), "![bad](media/%d/other.png)" % other)
        self.ok("event", str(w), "![bad](media/%d/../secret.png)" % w)
        self.ok("event", str(w), "untrusted prose")
        prompt = self.prompt(w)
        for phrase in ("Retry duplicates rows", "One row per key", "Compare both runs",
                       "before.png", "after.png", "pending", "show %d" % w):
            self.assertIn(phrase, prompt)
        for phrase in ("private draft", "unrelated issue", "other.png", "secret.png", "untrusted prose"):
            self.assertNotIn(phrase, prompt)
        self.assertEqual(self.q("SELECT status FROM approvals")[0]["status"], "pending")

    def test_restricted_parent_and_plain_parent_do_not_expand(self):
        for fields in ({"comms_rules": "internal only", "problem": "private subject"},
                       {"details": "private subject"}, {}):
            prompt = self.prompt(self.ws("Generic", **fields))
            self.assertNotIn("private subject", prompt)
            self.assertIn("Verify recovery. Log progress", prompt)

    def test_long_software_task_keeps_commands_and_limits_media(self):
        w = self.ws("Import", problem="Retry $(false)\n" + "x"*2000, outcome="y"*2000, next_step="z"*2000)
        for name in ("old", "first", "second"):
            self.ok("event", str(w), "![run](media/%d/%s.png)" % (w, name))
        prompt = self.prompt(w)
        self.assertIn("Retry $(false)", prompt)
        self.assertNotIn("\n", prompt)
        self.assertNotIn("old.png", prompt)
        self.assertIn("second.png", prompt)
        self.assertIn("done item:", prompt)
        self.assertLess(len(prompt), 1300)
