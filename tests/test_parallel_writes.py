"""Real worker loops, scoped file tools and durable turn undo."""
import json
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from haikode.agent import Agent
from haikode.permission import Permissions
from haikode.providers.gemini import GeminiProvider
from haikode.schema import CompletionChunk, ToolAborted, ToolCall
from haikode.session import SessionStore
from haikode.turn import TurnController


def action(name, **args):
    return CompletionChunk(tool_call_delta={
        "index": 0, "id": "call-" + name, "name": name, "arguments": json.dumps(args)})


def assignments(*paths):
    return {"tasks": [{"prompt": "job%d" % i, "files": list(files)}
                      for i, files in enumerate(paths)]}


class ParallelWriteTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.policy = Permissions(auto_approve=True)
        self.parent = Agent(GeminiProvider(), "test", permissions=self.policy,
                            cwd=str(self.root))
        self.parent.parallel_limit = 2

    def batch(self, args, stream):
        with patch.object(GeminiProvider, "stream", stream):
            return self.parent._run_tool(ToolCall("batch", "parallel_tasks", args), None)

    def test_two_writers_and_a_reader_share_one_durable_undo(self):
        old = self.root / "old.txt"
        new = self.root / "new.txt"
        old.write_bytes(b"before\r\n")
        self.parent.ctx.read_files.add(str(old))
        controller = TurnController(str(self.root), "gemini", "test",
                                    store_factory=lambda: SessionStore(self.root / "test.db"))
        self.addCleanup(controller.close)
        gate = threading.Barrier(2, timeout=5)
        seen = {}

        def stream(worker, messages, tools, model, max_tokens):
            if worker is self.parent.provider:
                if messages[-1].role == "user":
                    yield action("parallel_tasks", **assignments(["old.txt"], ["new.txt"], []))
                else:
                    yield CompletionChunk(text="Verified")
                return
            job = messages[1].content
            if messages[-1].role == "user":
                seen[job] = {t.name for t in tools}
                if job == "job2":
                    yield CompletionChunk(text="Reader")
                    return
                gate.wait()
                if job == "job0":
                    yield action("read", filePath="old.txt")
                else:
                    yield action("write", filePath="new.txt", content="created")
            elif job == "job0" and messages[-1].tool_call_id == "call-read":
                yield action("edit", filePath="old.txt", oldString="before", newString="after")
            else:
                yield CompletionChunk(text="Done")

        with patch.object(GeminiProvider, "stream", stream):
            result = controller.run_turn(self.parent, "Implement both")
        self.assertTrue(result.persisted, result.persistence_error)
        self.assertEqual(old.read_text(), "after\n")
        self.assertEqual(new.read_text(), "created")
        self.assertEqual(seen["job0"], {"read", "list", "grep", "glob",
                                        "write", "edit", "apply_patch"})
        self.assertEqual(seen["job2"], {"read", "list", "grep", "glob"})
        self.assertNotIn(str(old), self.parent.ctx.read_files)
        self.assertNotIn(str(new), self.parent.ctx.read_files)
        report = self.parent.messages[-2]
        for path in ("old.txt", "new.txt"):
            self.assertIn(path, report.content)
        self.assertCountEqual(controller.session.revert_last(), [str(old), str(new)])
        self.assertEqual(old.read_bytes(), b"before\r\n")
        self.assertFalse(new.exists())

    def test_canonical_overlap_or_escape_rejected_before_any_worker_starts(self):
        alias = self.root / "alias"
        alias.symlink_to(self.root)
        for path in ("alias/a", "dir/../a", "../escape"):
            with self.subTest(path=path), patch.object(GeminiProvider, "stream") as stream:
                self.parent._parallel_used = False
                msg = self.parent._run_tool(ToolCall("batch", "parallel_tasks",
                                                      assignments(["a"], [path])), None)
                stream.assert_not_called()
                self.assertIn("Error", msg.content)
                self.assertFalse(self.parent.ctx.modified_files)

    def test_writers_cannot_touch_unassigned_files_even_with_yolo(self):
        self.policy.yolo = True
        victim = self.root / "other"
        victim.write_text("original")
        (self.root / "alias").symlink_to(victim)
        patch_text = ("*** Begin Patch\n*** Add File: mine\n+new\n"
                      "*** Delete File: other\n*** End Patch")
        attempts = [action("write", filePath="alias", content="overwrite"),
                    action("edit", filePath="other", oldString="original", newString="bad"),
                    action("apply_patch", patchText=patch_text)]

        def stream(worker, messages, tools, model, max_tokens):
            if messages[1].content == "job1":
                yield CompletionChunk(text="Other assignment")
                return
            n = sum(m.role == "tool" for m in messages)
            if n < len(attempts):
                yield attempts[n]
            else:
                yield CompletionChunk(text=" ".join(m.content for m in messages if m.role == "tool"))

        report = self.batch(assignments(["mine"], ["other"]), stream)
        self.assertEqual(report.content.count("outside this agent's assignment"), 3)
        self.assertEqual(victim.read_text(), "original")
        self.assertFalse((self.root / "mine").exists())
        self.assertFalse(self.parent.ctx.modified_files)

    def test_move_checks_both_assignment_and_destination_permission(self):
        original = self.root / "source"
        original.write_text("old\n")
        patch_text = ("*** Begin Patch\n*** Update File: source\n*** Move to: dest\n"
                      "@@\n-old\n+new\n*** End Patch")

        def stream(worker, messages, tools, model, max_tokens):
            if messages[1].content == "job1":
                yield CompletionChunk(text="Reader")
            elif messages[-1].role == "user":
                yield action("read", filePath="source")
            elif messages[-1].tool_call_id == "call-read":
                yield action("apply_patch", patchText=patch_text)
            else:
                yield CompletionChunk(text=messages[-1].content)

        report = self.batch(assignments(["source"], []), stream)
        self.assertIn("outside this agent's assignment", report.content)
        self.assertTrue(original.exists())
        self.parent._parallel_used = False
        self.policy.config = SimpleNamespace(data={"permission": {"edit": {"dest": "deny"}}})
        report = self.batch(assignments(["source", "dest"], []), stream)
        self.assertIn("denied", report.content)
        self.assertEqual(original.read_text(), "old\n")
        self.assertFalse((self.root / "dest").exists())
        self.parent._parallel_used = False
        self.policy.config = None
        self.batch(assignments(["source", "dest"], []), stream)
        self.assertFalse(original.exists())
        self.assertEqual((self.root / "dest").read_text(), "new\n")
        self.assertEqual(self.parent.ctx.modified_files,
                         {str(original): "old\n", str(self.root / "dest"): None})

    def test_plan_and_filtered_tool_sets_cannot_acquire_write_tools(self):
        for agent in (Agent(GeminiProvider(), "test", agent_name="plan", cwd=str(self.root)),
                      Agent(GeminiProvider(), "test", tool_names=["task", "parallel_tasks",
                                                                  "read"], cwd=str(self.root))):
            self.parent = agent
            agent.parallel_limit = 2
            with patch.object(GeminiProvider, "stream") as stream:
                msg = agent._run_tool(ToolCall("batch", "parallel_tasks",
                                               assignments(["new"], [])), None)
                self.assertIn("unavailable", msg.content)
                stream.assert_not_called()
            self.assertFalse((self.root / "new").exists())

    def test_worker_must_read_for_itself_and_obey_denials(self):
        existing = self.root / "existing"
        existing.write_text("private")
        self.parent.ctx.read_files.add(str(existing))
        self.policy.config = SimpleNamespace(data={"permission": {"write": {"blocked": "deny"}}})

        def stream(worker, messages, tools, model, max_tokens):
            name = "existing" if messages[1].content == "job0" else "blocked"
            if messages[-1].role == "user":
                yield action("write", filePath=name, content="wrong")
            else:
                yield CompletionChunk(text=messages[-1].content)

        result = self.batch(assignments(["existing"], ["blocked"]), stream)
        self.assertIn("has not been read", result.content)
        self.assertIn("denied", result.content)
        self.assertEqual(existing.read_text(), "private")
        self.assertFalse((self.root / "blocked").exists())

    def test_permission_dialog_has_diff_and_cancellation_stops_pending_write(self):
        self.policy.auto_approve = False
        requests = []

        def approve(req):
            requests.append(req)
            self.parent.abort()
            return "once"

        self.policy.asker = approve

        def stream(worker, messages, tools, model, max_tokens):
            if messages[-1].role == "user":
                yield action("write", filePath=messages[1].content, content="secret draft")

        with self.assertRaises(ToolAborted):
            self.batch(assignments(["job0"], ["job1"]), stream)
        self.assertEqual(len(requests), 1)
        self.assertRegex(requests[0].title, r"Agent [12]/2")
        self.assertIn("+secret draft", requests[0].metadata["diff"])
        self.assertFalse(list(self.root.iterdir()))

    def test_worker_failure_and_parent_edits_keep_first_original(self):
        target = self.root / "shared"
        self.parent.ctx.modified_files[str(target)] = "start"
        target.write_text("coordinator edit")

        def stream(worker, messages, tools, model, max_tokens):
            if messages[1].content == "job1":
                yield CompletionChunk(text="Reader")
            elif messages[-1].role == "user":
                yield action("read", filePath="shared")
            elif messages[-1].tool_call_id == "call-read":
                yield action("write", filePath="shared", content="worker edit")
            else:
                raise RuntimeError("private transport details")

        report = self.batch(assignments(["shared"], []), stream)
        self.assertIn("Worker failed", report.content)
        self.assertIn("shared", report.content)
        self.assertNotIn("transport details", report.content)
        self.assertEqual(target.read_text(), "worker edit")
        self.assertEqual(self.parent.ctx.modified_files[str(target)], "start")

    def test_interrupt_after_write_keeps_undo_data(self):
        def stream(worker, messages, tools, model, max_tokens):
            if messages[1].content == "job1":
                yield CompletionChunk(text="Reader")
            elif messages[-1].role == "user":
                yield action("write", filePath="new", content="written")
            else:
                self.parent.abort()

        with self.assertRaises(ToolAborted):
            self.batch(assignments(["new"], []), stream)
        self.assertEqual((self.root / "new").read_text(), "written")
        self.assertEqual(self.parent.ctx.modified_files, {str(self.root / "new"): None})
        self.assertEqual(self.parent.ctx.activity["agents"], 0)

    def test_file_directory_conflicts_are_rejected_in_either_order(self):
        for args in (assignments(["a"], ["a/b"]),
                     assignments(["a/b/c"], ["a"]),
                     assignments(["a", "a/b"], [])):
            with self.subTest(args=args), patch.object(GeminiProvider, "stream") as stream:
                self.parent._parallel_used = False
                msg = self.parent._run_tool(ToolCall("batch", "parallel_tasks", args), None)
                self.assertIn("directory", msg.content)
                stream.assert_not_called()
                self.assertFalse(list(self.root.iterdir()))

    def test_sibling_files_share_a_new_directory(self):
        gate = threading.Barrier(2, timeout=5)

        def stream(worker, messages, tools, model, max_tokens):
            if messages[-1].role == "user":
                gate.wait()
                yield action("write", filePath="a/" + messages[1].content, content="ok")
            else:
                yield CompletionChunk(text="Done")

        self.batch(assignments(["a/job0"], ["a/job1"]), stream)
        self.assertEqual(sorted(p.name for p in (self.root / "a").iterdir()), ["job0", "job1"])

    def test_worker_snapshot_is_durable_before_join(self):
        # Simulate a hard stop after a real write. Exit from a subprocess so
        # no finally block or normal turn persistence can mask the defect.
        import os
        import subprocess
        import sys

        db = self.root / "session.db"
        dest = self.root / "target"
        dest.write_bytes(b"original\r\n")
        script = """
import os, sys
from pathlib import Path
from tests.test_parallel_writes import (Agent, GeminiProvider, Permissions, TurnController,
    SessionStore, action, assignments, CompletionChunk, patch)
root = Path(sys.argv[1])
agent = Agent(GeminiProvider(), "test", cwd=str(root), permissions=Permissions(auto_approve=True))
agent.parallel_limit = 2
controller = TurnController(str(root), "gemini", "test",
    store_factory=lambda: SessionStore(root / "session.db"))
def stream(worker, messages, tools, model, max_tokens):
    if worker is agent.provider:
        yield action("parallel_tasks", **assignments(["target"], []))
    elif messages[1].content == "job1":
        yield CompletionChunk(text="Reader")
    elif messages[-1].role == "user":
        yield action("read", filePath="target")
    elif messages[-1].tool_call_id == "call-read":
        yield action("write", filePath="target", content="changed")
    else:
        os._exit(23)
with patch.object(GeminiProvider, "stream", stream):
    controller.run_turn(agent, "Run tasks")
"""
        # Use the same package under test even for installed-package QA.
        import haikode
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(
            [str(Path(haikode.__file__).resolve().parents[1]),
             str(Path(__file__).resolve().parents[1])]))
        proc = subprocess.run([sys.executable, "-c", script, str(self.root)],
                              cwd=self.root, env=env, timeout=40)
        self.assertEqual(proc.returncode, 23)
        self.assertEqual(dest.read_text(), "changed")
        store = SessionStore(db)
        self.addCleanup(store.close)
        rows = store.list_sessions()
        self.assertEqual(len(rows), 1)
        session = store.load(rows[0]["id"])
        self.assertEqual(session.revert_last(), [str(dest)])
        self.assertEqual(dest.read_bytes(), b"original\r\n")

    def test_worker_cannot_replace_a_file_when_snapshot_commit_fails(self):
        controller = TurnController(str(self.root), "gemini", "test",
                                    store_factory=lambda: SessionStore(self.root / "test.db"))
        self.addCleanup(controller.close)

        def stream(worker, messages, tools, model, max_tokens):
            if worker is self.parent.provider and messages[-1].role == "user":
                yield action("parallel_tasks", **assignments(["new"], []))
            elif worker is not self.parent.provider and messages[1].content == "job0":
                if messages[-1].role == "user":
                    yield action("write", filePath="new", content="unsafe")
                else:
                    yield CompletionChunk(text=messages[-1].content)
            else:
                yield CompletionChunk(text="Done")

        with patch.object(GeminiProvider, "stream", stream), patch.object(
                controller.open_session(), "record_snapshot", side_effect=OSError("full")):
            controller.run_turn(self.parent, "Implement")
        self.assertFalse((self.root / "new").exists())
        self.assertIn("full", self.parent.messages[-2].content)
        self.assertFalse(self.parent.ctx.modified_files)

    def test_recheck_scope_after_permission_dialog(self):
        self.policy.auto_approve = False
        outside = self.root / "unassigned"
        outside.mkdir()
        alias = self.root / "dir"
        alias.mkdir()

        def approve(req):
            alias.rmdir()
            alias.symlink_to(outside, target_is_directory=True)
            return "once"

        self.policy.asker = approve

        def stream(worker, messages, tools, model, max_tokens):
            if messages[1].content == "job1":
                yield CompletionChunk(text="Reader")
            elif messages[-1].role == "user":
                yield action("write", filePath="dir/new", content="wrong")
            else:
                yield CompletionChunk(text=messages[-1].content)

        report = self.batch(assignments(["dir/new"], []), stream)
        self.assertIn("outside this agent's assignment", report.content)
        self.assertFalse((outside / "new").exists())

    def test_hardlinked_targets_cannot_be_assigned_twice(self):
        import os
        first = self.root / "first"
        first.write_text("same")
        try:
            os.link(first, self.root / "second")
        except (OSError, NotImplementedError):
            self.skipTest("hard links unavailable")
        with patch.object(GeminiProvider, "stream") as stream:
            msg = self.parent._run_tool(ToolCall("batch", "parallel_tasks",
                                                assignments(["first"], ["second"])), None)
            self.assertIn("same linked file", msg.content)
            stream.assert_not_called()
