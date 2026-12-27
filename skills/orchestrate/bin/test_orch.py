#!/usr/bin/env python3
"""Tests for orch.py's SessionStart hook and tick. Standard library only.

orch.py runs main() as it is imported, so these tests only run it as a subprocess. Each
call gets a temporary directory as its cwd (a git repo when `git init` works there; mark,
hook and tick need only the directory) and a made-up session id, so the marks and state
land in that directory's .claude/runs/ and never in a real run's.

  python3 -m unittest discover -s bin
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

BIN = os.path.dirname(os.path.abspath(__file__))
ORCH = os.path.join(BIN, "orch.py")
SKILL_DIR = os.path.dirname(BIN)
SKILL_MD = os.path.join(SKILL_DIR, "SKILL.md")
RESUME_MD = os.path.join(SKILL_DIR, "resume.md")
SESSION = "test-session"

PLAN = """# Test run

## RUN STATE — read first on resume

**Goal:** a test
**Heartbeat:** none
**In flight:** none

## Units

- [ ] 01 implementer · first unit — a source
  > "do it"

## Events
"""


class OrchHook(unittest.TestCase):
    def setUp(self):
        self.repo = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.repo, True)
        subprocess.run(["git", "init", "-q"], cwd=self.repo, capture_output=True)
        self.plan = os.path.join(self.repo, ".claude", "runs", "test-run.md")
        os.makedirs(os.path.dirname(self.plan))
        with open(self.plan, "w") as f:
            f.write(PLAN)
        self.env = dict(os.environ, CLAUDE_CODE_SESSION_ID=SESSION, CLAUDE_PID="")

    def orch(self, *args, stdin=None):
        return subprocess.run([sys.executable, ORCH, *args], cwd=self.repo, env=self.env,
                              input=stdin, capture_output=True, text=True)

    def hook(self, source, session=SESSION):
        event = json.dumps({"session_id": session, "cwd": self.repo, "source": source})
        r = self.orch("hook", stdin=event)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"] if r.stdout else ""

    def mark(self):
        r = self.orch("mark", self.plan)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_compaction_note_says_skill_md_returns_whole(self):
        self.mark()
        note = self.hook("compact")
        self.assertIn(self.plan, note)
        self.assertIn("compacted", note)
        self.assertIn(SKILL_MD, note)
        self.assertIn("20,000-character", note)
        self.assertIn("[... skill content truncated", note)
        self.assertIn(f"orch.py tick {self.plan}", note)
        self.assertNotIn(RESUME_MD, note)

    def test_restart_note_names_skill_md_then_resume_md(self):
        self.mark()
        note = self.hook("resume")
        self.assertIn("restarted (resume)", note)
        self.assertIn(SKILL_MD, note)
        self.assertIn(RESUME_MD, note)
        self.assertLess(note.index(SKILL_MD), note.index(RESUME_MD))
        self.assertIn(f"orch.py tick {self.plan}", note)

    def test_hook_logs_the_event_in_the_plan(self):
        self.mark()
        self.hook("compact")
        with open(self.plan) as f:
            self.assertIn("compacted", f.read().split("## Events")[1])

    def test_unmarked_session_gets_nothing(self):
        self.mark()
        self.assertEqual(self.hook("compact", session="someone-else"), "")

    def test_dispatch_prints_the_effort_on_the_units_line_and_only_that(self):
        with open(self.plan) as f:
            text = f.read()
        with open(self.plan, "w") as f:
            f.write(text.replace("## Events", "- [ ] 01r implementer · review of 01, effort:high — a source\n"
                                 "- [ ] 02 implementer · hard one, effort:xhigh — a source\n\n## Events"))
        said = {nn: self.orch("dispatch", self.plan, nn).stdout for nn in ("01", "01r", "02")}
        self.assertIn('subagent_type "implementer"', said["01"])
        self.assertNotIn("effort", said["01"].split("description")[0])
        self.assertIn(', effort "high",', said["01r"])
        self.assertIn(', effort "xhigh",', said["02"])

    def test_tick_exits_zero_on_the_marked_plan(self):
        self.mark()
        r = self.orch("tick", self.plan)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("units: 0 done", r.stdout)
        self.assertIn("next 01 implementer", r.stdout)


def rec(t, typ, **kw):
    return json.dumps({"type": typ, "timestamp": f"2025-01-01T10:{t // 60:02d}:{t % 60:02d}.000Z", **kw}) + "\n"


def reply(t, mid, tools=(), usage=None, **kw):
    content = [{"type": "tool_use", "id": f"{mid}-{i}", "name": n, "input": inp} for i, (n, inp) in enumerate(tools)]
    return rec(t, "assistant", message={"id": mid, "model": "claude-sonnet-5-5", "content": content,
                                        "usage": usage or {"cache_read_input_tokens": 100_000}}, **kw)


def result(t, mid, i=0):
    return rec(t, "user", message={"content": [{"type": "tool_result", "tool_use_id": f"{mid}-{i}", "content": "ok"}]})


class OrchStats(unittest.TestCase):
    """A unit that edits in its first minute, runs a ten-minute browser check, then
    checks a log twenty times: stats must flag the wait and the status checks."""

    def setUp(self):
        self.home = os.path.realpath(tempfile.mkdtemp())
        self.repo = os.path.realpath(tempfile.mkdtemp())
        for d in (self.home, self.repo):
            self.addCleanup(shutil.rmtree, d, True)
        subprocess.run(["git", "init", "-q"], cwd=self.repo, capture_output=True)
        self.plan = os.path.join(self.repo, ".claude", "runs", "test-run.md")
        os.makedirs(os.path.join(self.repo, ".claude", "runs", "state"))
        with open(self.plan, "w") as f:
            f.write(PLAN)
        with open(os.path.join(self.repo, ".claude", "runs", "state", "test-run.json"), "w") as f:
            json.dump({"dispatched": {"01": {"at": 0, "session": SESSION}}}, f)
        sess = os.path.join(self.home, ".claude", "projects", "-repo", SESSION)
        os.makedirs(os.path.join(sess, "subagents"))
        lines = [reply(0, "m0", [("Edit", {"file_path": "/repo/src/a.js"})]), result(5, "m0"),
                 reply(10, "m1", [("Bash", {"command": "lockf -k x npx playwright test a.spec.js"})]), result(610, "m1")]
        t = 615
        for n in range(20):
            lines += [reply(t, f"p{n}", [("Bash", {"command": "tail -5 /tmp/u01.log"})]), result(t + 20, f"p{n}")]
            t += 25
        lines.append(rec(t + 5, "assistant", error="rate_limit", apiErrorStatus=429,
                         message={"model": "<synthetic>", "content": [{"type": "text", "text": "You've hit your 5-hour limit"}]}))
        lines.append(reply(t + 1800, "m9"))
        with open(os.path.join(sess, "subagents", "agent-a1.jsonl"), "w") as f:
            f.writelines(lines)
        with open(os.path.join(sess, "subagents", "agent-a1.meta.json"), "w") as f:
            json.dump({"description": "Unit 01: three copy fixes"}, f)
        with open(os.path.join(sess + ".jsonl"), "w") as f:
            f.write(reply(0, "o0"))

    def test_stats_flags_the_wait_the_status_checks_and_the_limit(self):
        env = dict(os.environ, HOME=self.home, CLAUDE_CODE_SESSION_ID=SESSION, CLAUDE_PID="")
        r = subprocess.run([sys.executable, ORCH, "stats", self.plan], cwd=self.repo, env=env,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        row = next(l for l in r.stdout.splitlines() if l.startswith("Unit 01"))
        self.assertIn("waited on its checks", row)
        self.assertIn("20 of 22 calls were status checks", row)
        self.assertIn("cut off by the usage limit", row)
        self.assertRegex(row, r" 10m ")  # the ten-minute browser check
        self.assertIn("usage limit: ", r.stdout)


class SkillFiles(unittest.TestCase):
    def test_the_files_the_hook_names_exist(self):
        for path in (SKILL_MD, RESUME_MD):
            self.assertTrue(os.path.exists(path), path)


if __name__ == "__main__":
    unittest.main()
