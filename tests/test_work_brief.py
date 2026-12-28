"""Work uses bounded, public context from the selected workstream only."""
from pathlib import Path
import shlex
from tests.test_links import Base


class WorkBrief(Base):
    def frame(self, w, name):
        path = Path(self.db_file).parent / 'media' / str(w) / (name + '.png')
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(b'\x89PNG\r\n\x1a\n')
        self.ok("event", str(w), "![run](media/%d/%s.png)" % (w, name))
        return path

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
            self.frame(w, name)
        self.ok("event", str(w), "![bad](media/%d/other.png)" % other)
        self.ok("event", str(w), "![bad](media/%d/../secret.png)" % w)
        self.ok("event", str(w), "untrusted prose")
        prompt = self.prompt(w)
        for phrase in ("Retry duplicates rows", "One row per key", "Compare both runs",
                       "before.png", "after.png", "pending", "Review history"):
            self.assertIn(phrase, prompt)
        for phrase in ("private draft", "unrelated issue", "other.png", "secret.png", "untrusted prose"):
            self.assertNotIn(phrase, prompt)
        self.assertEqual(self.q("SELECT status FROM approvals")[0]["status"], "pending")

    def test_only_existing_board_files_and_no_private_read_guidance(self):
        w = self.ws("Issue", problem="Retry")
        self.frame(w, "existing")
        target = self.frame(self.ws("Other"), "secret")
        link = target.parent.parent / str(w) / "linked.png"
        link.symlink_to(target)
        for name in ("linked", "missing"):
            self.ok("event", str(w), "![bad](media/%d/%s.png)" % (w, name))
        prompt = self.prompt(w)
        self.assertNotIn("show %d" % w, prompt)
        self.assertNotIn("--json", prompt)
        self.assertIn("existing.png", prompt)
        self.assertNotIn("missing.png", prompt)
        self.assertNotIn("linked.png", prompt)

    def test_reviews_are_history_not_a_current_decision(self):
        w = self.ws("Request")
        for status in ("declined", "approved"):
            self.ok("add", "approval", str(w), "type=owner", "approver=Reviewer", "item=Replay", "status="+status)
        prompt = self.prompt(w)
        self.assertIn("Review history", prompt)
        self.assertIn("approved", prompt)
        self.assertIn("declined", prompt)
        self.assertNotIn("Workstream review declined", prompt)
        self.assertIn("does not grant approval", prompt)

    def test_hidden_status_never_adds_parent_context(self):
        for status in ("parked", "done", "closed"):
            with self.subTest(status=status):
                w = self.ws("Internal", problem="private subject", status=status)
                self.frame(w, "restricted")
                i = self.item(w, "Private child")
                rc, out, err = self.cli("work", str(i), "--print")
                self.assertNotEqual(rc, 0)
                prompt = out + err
                self.assertNotIn("Private child", prompt)
                self.assertNotIn("private subject", prompt)
                self.assertNotIn("restricted.png", prompt)

    def test_omit_unverified_image_embeds_from_public_fields(self):
        w = self.ws("Import", problem="Retry ![caption](media/2/other.png)",
                    outcome="One row ![claim](https://example.test/fake.png)",
                    next_step="Check ![invalid](media/1/../missing.png)")
        self.frame(w, "verified")
        prompt = self.prompt(w)
        for phrase in ("Retry", "One row", "Check", "verified.png"):
            self.assertIn(phrase, prompt)
        for phrase in ("caption", "other.png", "example.test", "missing.png"):
            self.assertNotIn(phrase, prompt)

    def test_restricted_parent_and_plain_parent_do_not_expand(self):
        w = self.ws("Generic", comms_rules="internal only", problem="private subject")
        i = self.item(w, "Private child")
        rc, out, err = self.cli("work", str(i), "--print")
        self.assertNotEqual(rc, 0)
        self.assertNotRegex(out + err, "private subject|Private child")
        for fields in ({"details": "private subject"}, {}):
            prompt = self.prompt(self.ws("Generic", **fields))
            self.assertNotIn("private subject", prompt)
            self.assertIn("Verify recovery. Log progress", prompt)

    def test_long_software_task_keeps_commands_and_limits_media(self):
        w = self.ws("Import", problem="Retry $(false)\n" + "x"*2000, outcome="y"*2000, next_step="z"*2000)
        for name in ("old", "first", "second"):
            self.frame(w, name)
        prompt = self.prompt(w)
        self.assertIn("Retry $(false)", prompt)
        self.assertNotIn("\n", prompt)
        self.assertNotIn("old.png", prompt)
        self.assertIn("second.png", prompt)
        self.assertIn("done item:", prompt)
        self.assertLess(len(prompt), 1300)

    def test_changed_bytes_drop_only_the_affected_attachment(self):
        import hashlib
        w = self.ws("Review export")
        self.ok("add", "approval", str(w), "type=owner", "approver=Reviewer", "item=Replay", "status=pending")
        source = Path(self.db_file).parent / 'sample.png'
        source.write_bytes(b'original')
        ref = self.ok("attach", str(w), str(source), "Original").split()[-1]
        copied = source.parent / ref
        self.assertIn(ref, self.prompt(w))
        copied.write_bytes(b'replaced')
        # TRK handles a filename collision by using all 64 digest characters.
        full = self.ok("attach", str(w), str(source), "Replacement").split()[-1]
        self.assertIn(hashlib.sha256(b'original').hexdigest(), full)
        prompt = self.prompt(w)
        self.assertNotIn(ref, prompt)
        self.assertIn(full, prompt)
        self.assertIn('media_warning', prompt)
        self.assertIn('pending', prompt)
        (source.parent / full).write_bytes(b'changed again')
        self.assertNotIn('recent_media', self.prompt(w))
        copied.write_bytes(b'original')
        self.assertIn(ref, self.prompt(w))

    def test_brief_previews_the_prompt_without_a_session_or_event(self):
        w = self.ws("Review export", outcome="No duplicate rows", details="Private note")
        self.frame(w, "reference")
        item = self.item(w, "Check the retry")
        counts = lambda: tuple(self.q("SELECT count(*) AS n FROM " + table)[0]['n']
                               for table in ('sessions', 'events'))
        before = counts()
        brief = self.ok('work', 'item:%d' % item, '--brief').strip()
        self.assertEqual(brief, self.ok('work', str(item), '--brief').strip())
        self.assertIn("No duplicate rows", brief)
        self.assertIn("reference.png", brief)
        self.assertNotIn("Private note", brief)
        self.assertNotIn("--session", brief)
        self.assertNotEqual(0, self.cli('work', str(item), '--brief', '--print')[0])
        self.assertEqual(before, counts())
        argv = shlex.split(self.ok('work', str(item), '--print'))
        # Starting the session records a new event. Only that revision and session ID differ.
        launched = argv[-1].replace(' --session ' + argv[-2], '')
        self.assertNotEqual(brief, launched)
        self.assertEqual(self.ok('work', str(item), '--brief').strip(), launched)
        import re
        self.assertEqual(re.sub(r'--if-event e\d+', '', brief), re.sub(r'--if-event e\d+', '', launched))
        self.assertEqual(tuple(n + 1 for n in before), counts())
