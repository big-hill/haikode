"""
The turn lifecycle: does the DEFAULT front end actually write anything?

Every test here exists because an audit reproduced the opposite. The whole
lifecycle — mention expansion, session, checkpoint, persistence, snapshots —
used to live inside REPL.send(), so the curses TUI ran agent.run() directly
and left no session rows, no snapshots and no checkpoints behind. /undo, the
session counts and the resume dialog all described state the primary interface
had never created, `--continue` was erased by TUI startup, a prompt typed
during a run was silently discarded, and a failed write was swallowed.

So these assert connections and behaviour that only hold when both front ends
go through TurnController.run_turn().
"""

import io
import os
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from haikode import main as main_mod  # noqa: E402
from haikode import repl as repl_mod  # noqa: E402
from haikode import session as session_mod  # noqa: E402
from haikode import tui as tui_module  # noqa: E402
from haikode import turn as turn_mod  # noqa: E402
from haikode.agent import Agent  # noqa: E402
from haikode.config import Config  # noqa: E402
from haikode.context import clear_summary_cache  # noqa: E402
from haikode.palette import CommandUnavailable, DEFAULT_COMMANDS  # noqa: E402
from haikode.permission import Permissions  # noqa: E402
from haikode.schema import CompletionChunk, Msg  # noqa: E402
from haikode.turn import ASYNC, MODAL, SYNC, TURN, TurnController  # noqa: E402


class StubCtx:
    """Stands in for a ToolContext: the turn only reads modified_files."""

    def __init__(self):
        self.modified_files = {}
        self.read_files = set()
        self.todos = []


class StubAgent:
    """Stands in for Agent: streams a reply and reports one edited file."""

    def __init__(self, edited=None, reply="done", boom=None):
        self.messages = []
        self.ctx = StubCtx()
        self.tokens = {"input": 3, "output": 4}
        self.model = "stub-model"
        self.warnings = []
        self.registry = None
        self.calls = []
        self.aborted = False
        self.edited = edited
        self.reply = reply
        self.boom = boom

    def run(self, message, on_text=None, on_event=None):
        self.calls.append(message)
        self.messages.append(Msg(role="user", content=message))
        if self.boom is not None:
            raise self.boom
        self.messages.append(Msg(role="assistant", content=self.reply))
        if self.edited is not None:
            self.ctx.modified_files[str(self.edited)] = "before the run\n"
        if on_text:
            on_text(self.reply)
        return self.reply

    def abort(self):
        self.aborted = True

    def clear(self):
        self.messages = []

    def refresh_memory(self):
        pass


class SummaryCountingProvider:
    """One deterministic summariser; a main response is not needed here."""

    name = "summary-counter"

    def __init__(self):
        self.calls = 0

    def stream(self, messages, tools, model, max_tokens):
        self.calls += 1
        yield CompletionChunk(text="## Objective\n- preserve the raw session")
        yield CompletionChunk(stop_reason="stop",
                              usage={"input": 101, "output": 7})


class TurnTestCase(unittest.TestCase):
    """A project directory and a private session database."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="haikode-turn-")
        self.home = tempfile.mkdtemp(prefix="haikode-turn-home-")
        self.db = Path(self.home, "sessions.db")
        self._patch = patch.object(session_mod, "default_db_path", lambda: self.db)
        self._patch.start()
        self.addCleanup(self._patch.stop)

    def controller(self):
        controller = TurnController(cwd=self.dir, provider_name="p", model="m")
        self.addCleanup(controller.close)
        return controller

    def make_config(self):
        config = Config(path=str(Path(self.home, "config.json")))
        config.data["providers"] = {
            "p": {"base_url": "http://127.0.0.1:1", "model": "m",
                  "requires_key": False}}
        config.data["default_provider"] = "p"
        return config

    def make_repl(self, agent=None):
        """A real REPL whose agent is a stub, so send() runs the real path."""
        repl = repl_mod.REPL(self.make_config(), cwd=self.dir)
        self.addCleanup(repl.turn.close)
        repl.agent = agent if agent is not None else StubAgent()
        return repl

    def rows(self):
        store = session_mod.SessionStore()
        try:
            return store.list_sessions(cwd=self.dir)
        finally:
            store.close()

    def only_session(self):
        rows = self.rows()
        self.assertEqual(len(rows), 1, rows)
        store = session_mod.SessionStore()
        self.addCleanup(store.close)
        return store.load(rows[0]["id"])


# --------------------------------------------------------------------------
# 1. both front ends persist
# --------------------------------------------------------------------------


class BothFrontEndsPersistATurn(TurnTestCase):
    """The blocker: only the fallback REPL was writing anything."""

    def _edited_file(self):
        path = Path(self.dir, "edited.txt")
        path.write_text("after the run\n")
        return path

    def test_run_turn_writes_messages_and_snapshots(self):
        edited = self._edited_file()
        controller = self.controller()
        agent = StubAgent(edited=edited)
        result = controller.run_turn(agent, "fix the parser")

        self.assertTrue(result.persisted)
        self.assertEqual(result.persistence_error, "")
        session = self.only_session()
        self.assertEqual([m.content for m in session.messages],
                         ["fix the parser", "done"])
        self.assertEqual(session.snapshots(result.checkpoint or 0),
                         {os.path.realpath(str(edited)): "before the run\n"})

    def test_the_tui_turn_path_persists_exactly_like_the_repl(self):
        """The TUI's worker body must go through the same controller."""
        edited = self._edited_file()
        ui = tui_module.TUI(lambda: None, config=None, cwd=self.dir,
                            turn=self.controller())
        agent = StubAgent(edited=edited)
        ui.agent = agent
        token = object()
        ui._run_token = token
        ui._run_agent("fix the parser", agent, token)
        ui._pump()

        session = self.only_session()
        self.assertEqual([m.content for m in session.messages],
                         ["fix the parser", "done"])
        self.assertTrue(session.snapshots())
        self.assertEqual(ui.turn.session.id, session.id)
        self.assertTrue(ui.turn.undo_available)

    def test_the_repl_send_path_persists_exactly_like_the_tui(self):
        edited = self._edited_file()
        repl = self.make_repl(StubAgent(edited=edited))
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            repl.send("fix the parser")

        session = self.only_session()
        self.assertEqual([m.content for m in session.messages],
                         ["fix the parser", "done"])
        # And the revert point is real: undo restores the pre-run content.
        self.assertEqual(session.revert_last(),
                         [os.path.realpath(str(edited))])
        self.assertEqual(edited.read_text(), "before the run\n")
        self.assertTrue(repl.turn.undo_available)

    def test_a_second_turn_appends_rather_than_reopening(self):
        controller = self.controller()
        agent = StubAgent()
        controller.run_turn(agent, "one")
        controller.run_turn(agent, "two")
        self.assertEqual(len(self.rows()), 1)
        self.assertEqual([m.content for m in self.only_session().messages],
                         ["one", "done", "two", "done"])

    def test_a_fresh_desktop_style_worker_reuses_the_compaction_checkpoint(self):
        clear_summary_cache()
        self.addCleanup(clear_summary_cache)
        controller = self.controller()
        session = controller.open_session()
        for index in range(80):
            session.append(Msg(
                role="user" if index % 2 == 0 else "assistant",
                content=("long-%s-" % self.dir) + "x" * 1200 + str(index)))

        first_provider = SummaryCountingProvider()
        first = Agent(first_provider, "m", cwd=self.dir,
                      context_window=20_000, tool_names=[],
                      permissions=Permissions(auto_approve=True))
        first.messages = list(session.messages)
        first._messages_for_llm()
        self.assertEqual(first_provider.calls, 1)

        result = turn_mod.TurnResult()
        controller._persist(first, "long session", result)
        self.assertTrue(result.persisted)
        self.assertIsNotNone(session.load_context_checkpoint())

        # A new process has no in-memory summary LRU.  The durable projection,
        # not that process-local cache, is what must prevent a second call.
        clear_summary_cache()
        resumed = controller.store().load(session.id)
        controller.adopt(resumed)
        second_provider = SummaryCountingProvider()
        second = Agent(second_provider, "m", cwd=self.dir,
                       context_window=20_000, tool_names=[],
                       permissions=Permissions(auto_approve=True))
        second.messages = list(resumed.messages)
        controller._restore_context_checkpoint(second)
        sent = second._messages_for_llm()

        self.assertEqual(second_provider.calls, 0)
        self.assertEqual(len(second.messages), 80)  # lossless raw transcript
        self.assertTrue(any((message.display or {}).get("summary")
                            for message in sent))

    def test_mentions_are_expanded_and_reported_once(self):
        Path(self.dir, "notes.md").write_text("the parser drops commas")
        controller = self.controller()
        agent = StubAgent()
        seen = []
        result = controller.run_turn(agent, "look at @notes.md",
                                     on_attach=seen.append)
        self.assertIn("the parser drops commas", agent.calls[0])
        self.assertEqual(len(seen), 1)
        self.assertTrue(result.attached)

    def test_an_interrupted_turn_still_leaves_a_transcript(self):
        controller = self.controller()
        agent = StubAgent(boom=KeyboardInterrupt())
        result = controller.run_turn(agent, "long job")
        self.assertTrue(result.interrupted)
        self.assertTrue(agent.aborted)
        self.assertEqual([m.content for m in self.only_session().messages],
                         ["long job"])

    def test_a_failed_run_is_reported_not_raised(self):
        controller = self.controller()
        agent = StubAgent(boom=RuntimeError("provider exploded"))
        result = controller.run_turn(agent, "hello")
        self.assertIn("provider exploded", result.error)
        self.assertEqual([m.content for m in self.only_session().messages],
                         ["hello"])

    def test_a_turn_that_produced_nothing_leaves_no_empty_session(self):
        """A stub front end must not litter the user's session list."""
        controller = self.controller()

        class Nothing:
            messages = []

            def run(self, *_args, **_kwargs):
                raise AttributeError("no agent here")

        controller.run_turn(Nothing(), "hello")
        self.assertEqual(self.rows(), [])


# --------------------------------------------------------------------------
# 2. --continue survives TUI startup
# --------------------------------------------------------------------------


class ContinueSurvivesStartup(TurnTestCase):
    """`haikode --continue` resumed, then TUI startup rebuilt and erased it."""

    def setUp(self):
        super().setUp()
        self.config = Config(path=str(Path(self.home, "config.json")))
        self.config.data["providers"] = {
            "p": {"base_url": "http://127.0.0.1:1", "model": "m",
                  "requires_key": False}}
        self.config.data["default_provider"] = "p"

    def _seed(self):
        store = session_mod.SessionStore()
        self.addCleanup(store.close)
        session = store.new_session(self.dir, "p", "m", "Earlier work")
        session.append(Msg(role="user", content="earlier question"))
        return session

    def _resumed_repl(self):
        args = main_mod.build_parser().parse_args(["--continue"])
        with redirect_stdout(io.StringIO()):
            return main_mod.build_repl(self.config, args, self.dir)

    def test_the_tui_is_handed_the_resumed_agent_and_session(self):
        session = self._seed()
        repl = self._resumed_repl()
        captured = {}
        with patch.object(tui_module, "run_tui", lambda **kw: captured.update(kw)):
            main_mod._start_tui(repl, self.config, self.dir)
        self.assertIs(captured["agent"], repl.agent)
        self.assertIs(captured["turn"], repl.turn)
        self.assertEqual(captured["turn"].session.id, session.id)

    def test_startup_adopts_that_agent_instead_of_rebuilding_it(self):
        self._seed()
        repl = self._resumed_repl()
        captured = {}
        with patch.object(tui_module, "run_tui", lambda **kw: captured.update(kw)):
            main_mod._start_tui(repl, self.config, self.dir)
        ui = tui_module.TUI(captured["agent_factory"], self.config, self.dir,
                            on_command=captured["on_command"],
                            agent=captured["agent"], turn=captured["turn"])
        # This is the call _attach makes; before the fix it went straight to
        # the factory, which runs new_conversation() and wipes the resumption.
        agent = ui._startup_agent()
        self.assertIs(agent, repl.agent)
        self.assertEqual([m.content for m in agent.messages],
                         ["earlier question"])

    def test_the_command_layer_is_reachable_for_classification(self):
        """The TUI feature-detects the registry behind on_command: without it
        the palette lists no slash commands and every custom command falls
        back to the blocking send() path."""
        self._seed()
        repl = self._resumed_repl()
        captured = {}
        with patch.object(tui_module, "run_tui", lambda **kw: captured.update(kw)):
            main_mod._start_tui(repl, self.config, self.dir)
        ui = tui_module.TUI(captured["agent_factory"], self.config, self.dir,
                            on_command=captured["on_command"])
        self.assertIs(ui._command_registry(), repl.commands)
        self.assertIsNotNone(ui._build_palette().get("cmd.undo"))

    def test_the_factory_is_still_what_new_uses(self):
        self._seed()
        repl = self._resumed_repl()
        captured = {}
        with patch.object(tui_module, "run_tui", lambda **kw: captured.update(kw)):
            main_mod._start_tui(repl, self.config, self.dir)
        self.assertEqual(captured["agent_factory"]().messages, [])

    def test_a_turn_after_resuming_appends_to_the_resumed_session(self):
        session = self._seed()
        repl = self._resumed_repl()
        repl.agent = StubAgent()
        repl.agent.messages = list(session.messages)
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            repl.send("and now this")
        self.assertEqual(len(self.rows()), 1)
        self.assertEqual([m.content for m in self.only_session().messages],
                         ["earlier question", "and now this", "done"])


# --------------------------------------------------------------------------
# 3. a persistence failure is visible
# --------------------------------------------------------------------------


class BrokenStore:
    def __init__(self, *_args, **_kwargs):
        raise RuntimeError("no sqlite3 here")


class ResumeRouteNoteTests(TurnTestCase):
    """Resuming on a different provider/model says so.

    The stored reasoning blocks replay only on the dialect and model that
    signed them, so a session carried from gpt to grok silently loses their
    benefit. That is the correct behaviour -- foreign signatures are
    unusable -- but it must not be invisible: the one line here is the
    contract made legible at the moment it applies.
    """

    def _session(self, provider="chatgpt", model="gpt-5.6-sol"):
        controller = self.controller()
        store = controller.store()
        return store.new_session(self.dir, provider, model, title="carried")

    def test_same_route_gets_no_note(self):
        session = self._session(provider="p", model="m")
        self.assertEqual("", turn_mod.resume_note(session, "p", "m"))

    def test_a_different_provider_is_said_out_loud(self):
        session = self._session()
        note = turn_mod.resume_note(session, "supergrok", "grok-4.6")
        self.assertIn("chatgpt/gpt-5.6-sol", note)
        self.assertIn("supergrok/grok-4.6", note)
        self.assertIn("reasoning", note)

    def test_a_model_change_within_a_provider_counts_too(self):
        session = self._session()
        note = turn_mod.resume_note(session, "chatgpt", "gpt-5.6-luna")
        self.assertIn("gpt-5.6-luna", note)

    def test_a_rowless_route_stays_silent(self):
        session = self._session(provider="", model="")
        self.assertEqual("", turn_mod.resume_note(session, "p", "m"))

    def test_the_repl_resume_refuses_a_missing_saved_provider(self):
        repl = self.make_repl()
        store = repl.turn.store()
        session = store.new_session(self.dir, "another-provider",
                                    "another-model", title="from elsewhere")
        text = repl.adopt_session(session)
        self.assertIn("[error]", text)
        self.assertIn("another-provider", text)
        self.assertIsNone(repl.session)

    def test_the_repl_resume_stays_quiet_on_the_same_route(self):
        repl = self.make_repl()
        store = repl.turn.store()
        session = store.new_session(self.dir, repl.provider_name,
                                    getattr(repl.agent, "model", "") or "",
                                    title="same route")
        text = repl.adopt_session(session)
        self.assertIn("Resumed", text)
        self.assertNotIn("reasoning", text)


class PersistenceFailureIsVisible(TurnTestCase):
    """Swallowing this is how both front ends offered an undo that could not
    work; the user only found out when nothing was reverted."""

    def test_a_store_that_cannot_open_marks_the_controller(self):
        controller = self.controller()
        with patch.object(session_mod, "SessionStore", BrokenStore):
            result = controller.run_turn(StubAgent(), "hello")
        self.assertIn("no sqlite3 here", result.persistence_error)
        self.assertFalse(result.persisted)
        self.assertFalse(controller.undo_available)
        self.assertIn("undo unavailable", controller.persistence_notice())

    def test_a_failed_append_marks_the_controller(self):
        controller = self.controller()
        with patch.object(session_mod.Session, "append",
                          side_effect=OSError("disk full")):
            result = controller.run_turn(StubAgent(), "hello")
        self.assertIn("disk full", result.persistence_error)
        self.assertFalse(controller.undo_available)

    def test_a_clean_turn_clears_it_again(self):
        controller = self.controller()
        with patch.object(session_mod.Session, "append",
                          side_effect=OSError("disk full")):
            controller.run_turn(StubAgent(), "hello")
        self.assertTrue(controller.persistence_error)
        controller.run_turn(StubAgent(), "again")
        self.assertEqual(controller.persistence_error, "")
        self.assertTrue(controller.undo_available)

    def test_the_repl_says_so_instead_of_staying_silent(self):
        repl = self.make_repl()
        stderr = io.StringIO()
        with patch.object(session_mod, "SessionStore", BrokenStore):
            with redirect_stdout(io.StringIO()), redirect_stderr(stderr):
                repl.send("hello")
        self.assertIn("undo unavailable", stderr.getvalue())

    def test_the_repl_help_stops_advertising_undo(self):
        repl = self.make_repl()
        self.assertNotIn("/undo is unavailable", repl._cmd_help(""))
        repl.turn.persistence_error = "session not saved: disk full"
        self.assertIn("/undo is unavailable", repl._cmd_help(""))

    def test_the_repl_refuses_to_pretend_undo_works(self):
        repl = self.make_repl()
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            repl.send("hello")
        self.assertNotIn("undo unavailable", repl._cmd_undo(""))
        repl.turn.persistence_error = "session not saved: disk full"
        self.assertIn("undo unavailable", repl._cmd_undo(""))

    def test_the_tui_shows_it_in_the_transcript_and_the_footer(self):
        ui = tui_module.TUI(lambda: None, config=None, cwd=self.dir,
                            turn=self.controller())
        agent = StubAgent()
        ui.agent = agent
        token = object()
        ui._run_token = token
        with patch.object(session_mod, "SessionStore", BrokenStore):
            ui._run_agent("hello", agent, token)
            ui._pump()
        errors = [e.text for e in ui.transcript.entries if e.kind == "error"]
        self.assertTrue(any("undo unavailable" in text for text in errors), errors)
        self.assertIn("undo unavailable", ui.turn.persistence_notice())

    def test_the_tui_stops_offering_undo_while_it_holds(self):
        controller = self.controller()
        ui = tui_module.TUI(lambda: None, config=None, cwd=self.dir,
                            turn=controller)
        controller.run_turn(StubAgent(), "hello")
        self.assertTrue(ui._undo_available())
        controller.persistence_error = "session not saved: disk full"
        self.assertFalse(ui._undo_available())

    def test_the_notice_is_only_repeated_when_it_changes(self):
        ui = tui_module.TUI(lambda: None, config=None, cwd=self.dir,
                            turn=self.controller())
        ui.turn.persistence_error = "disk full"
        ui._announce_persistence()
        ui._announce_persistence()
        self.assertEqual(len([e for e in ui.transcript.entries
                              if e.kind == "error"]), 1)


# --------------------------------------------------------------------------
# 4. enter during a run queues instead of discarding
# --------------------------------------------------------------------------


class EnterDuringARunQueues(TurnTestCase):
    """The buffer was cleared before the "still working" check ran, so a
    follow-up typed during a run simply vanished."""

    def make_tui(self):
        ui = tui_module.TUI(lambda: None, config=None, cwd=self.dir,
                            turn=self.controller())
        ui.agent = StubAgent()
        return ui

    def test_the_typed_text_is_kept(self):
        ui = self.make_tui()
        ui.running = True
        ui.buffer = "and also rename the file"
        ui.cursor = len(ui.buffer)
        ui._on_enter()
        self.assertEqual(ui.queued, ["and also rename the file"])
        self.assertEqual(ui.buffer, "")

    def test_the_queue_is_visible(self):
        """In the band above the prompt, not in the transcript.

        It used to be written into the transcript, where the next tool call
        scrolled it away while the user was still waiting for it.
        """
        ui = self.make_tui()
        ui.running = True
        ui.buffer = "and also rename the file"
        ui._on_enter()
        pinned = " ".join(line.text for line in ui._pinned_queue_lines(60))
        self.assertIn("and also rename the file", pinned)
        self.assertIn("queued", ui.status_hint)

    def test_it_is_sent_when_the_run_completes(self):
        ui = self.make_tui()
        sent = []
        ui._submit = sent.append
        ui.running = True
        ui.queued = ["the follow-up"]
        token = object()
        ui._run_token = token
        ui._queue.put(("done", None, token))
        ui._pump()
        self.assertEqual(sent, ["the follow-up"])
        self.assertEqual(ui.queued, [])

    def test_interrupting_drops_the_queue(self):
        ui = self.make_tui()
        ui.running = True
        ui.queued = ["the follow-up"]
        ui._interrupt()
        self.assertEqual(ui.queued, [])
        self.assertTrue(any("discarded" in e.text
                            for e in ui.transcript.entries))

    def test_a_new_session_drops_the_queue(self):
        ui = self.make_tui()
        ui.agent_factory = lambda: StubAgent()
        ui.queued = ["the follow-up"]
        ui._new_session()
        self.assertEqual(ui.queued, [])

    def test_a_slash_command_typed_mid_run_still_dispatches(self):
        ui = self.make_tui()
        seen = []
        ui.on_command = lambda line: seen.append(line) or "ok"
        ui.running = True
        ui.buffer = "/tools"
        ui._on_enter()
        self.assertEqual(seen, ["/tools"])
        self.assertEqual(ui.queued, [])


# --------------------------------------------------------------------------
# 5. commands reach the right execution mode
# --------------------------------------------------------------------------


class CommandsAreClassified(unittest.TestCase):
    def test_local_commands_are_synchronous(self):
        for line in ("/tools", "/todos", "/memory", "/undo", "/export out.md",
                     "/permissions"):
            self.assertEqual(turn_mod.command_mode(line), SYNC, line)

    def test_network_and_keystore_commands_are_asynchronous(self):
        for line in ("/models", "/model openai/gpt-4o", "/provider openai",
                     "/keys", "/logout openai", "/status", "/update", "/compact"):
            self.assertEqual(turn_mod.command_mode(line), ASYNC, line)

    def test_login_needs_a_modal(self):
        self.assertEqual(turn_mod.command_mode("/login"), MODAL)
        self.assertEqual(turn_mod.command_mode("/login openai"), MODAL)

    def test_init_and_custom_commands_are_turns(self):
        self.assertEqual(turn_mod.command_mode("/init"), TURN)
        self.assertEqual(turn_mod.command_mode("/review", custom=True), TURN)

    def test_the_name_is_taken_from_the_line(self):
        self.assertEqual(turn_mod.command_name("/model  openai/gpt-4o"), "model")
        self.assertEqual(turn_mod.command_name(""), "")


class TUIDispatchesEachClassCorrectly(TurnTestCase):
    """curses owns the only UI thread: a command that blocks it freezes the
    app, and one that reads stdin is invisible while it does."""

    def make_tui(self):
        ui = tui_module.TUI(lambda: None, config=None, cwd=self.dir,
                            turn=self.controller())
        ui.agent = StubAgent()
        self.calls = []
        ui.on_command = lambda line: self.calls.append(line) or "ok"
        self.async_jobs = []
        ui._run_async = lambda label, work, done=None, **options: \
            self.async_jobs.append((label, work, done, options))
        self.submitted = []
        ui._submit = self.submitted.append
        return ui

    def test_a_sync_command_runs_inline(self):
        ui = self.make_tui()
        ui._dispatch_command("/tools")
        self.assertEqual(self.calls, ["/tools"])
        self.assertEqual(self.async_jobs, [])

    def test_a_keystore_command_goes_to_a_worker(self):
        ui = self.make_tui()
        ui._dispatch_command("/keys")
        self.assertEqual(self.calls, [])          # not on the curses thread
        self.assertEqual(len(self.async_jobs), 1)
        label, work, _done, options = self.async_jobs[0]
        self.assertEqual(label, "keys")
        self.assertTrue(options["cancellable"])
        self.assertEqual(work(), "ok")            # the worker does the work
        self.assertEqual(self.calls, ["/keys"])

    def test_update_goes_to_a_non_cancellable_worker(self):
        ui = self.make_tui()
        ui._dispatch_command("/update")
        self.assertEqual(self.calls, [])
        self.assertEqual(len(self.async_jobs), 1)
        label, work, _done, options = self.async_jobs[0]
        self.assertEqual(label, "update")
        self.assertFalse(options["cancellable"])
        self.assertEqual(work(), "ok")
        self.assertEqual(self.calls, ["/update"])

    def test_login_opens_a_modal_and_never_touches_the_command_layer(self):
        ui = self.make_tui()
        ui._dispatch_command("/login openai")
        self.assertIsNotNone(ui.dialog)
        self.assertEqual(ui.dialog.name, "login")
        self.assertEqual(self.calls, [])
        self.assertEqual(self.async_jobs, [])

    def test_the_login_modal_masks_the_key(self):
        ui = self.make_tui()
        ui._dispatch_command("/login openai")
        field = [f for f in ui.dialog.fields if f.name == "key"][0]
        field.value = "sk-secret"
        view = tui_module.form_view(ui.dialog, 50, 12, tui_module.Glyphs(False))
        rendered = "\n".join("".join(text for text, _ in row) for row in view.rows)
        self.assertNotIn("sk-secret", rendered)
        self.assertIn("*********", rendered)
        # ...and the value the submit handler reads is still the real one.
        self.assertEqual(ui.dialog.values()["key"], "sk-secret")

    def test_saving_a_key_happens_off_the_curses_thread(self):
        ui = self.make_tui()
        ui._dispatch_command("/login openai")
        stored = {}
        ui.config = SimpleNamespace(
            data={"providers": {"openai": {"requires_key": True}}},
            set_api_key=lambda name, key: stored.setdefault(name, key) and "keystore")
        for field in ui.dialog.fields:
            field.value = "openai" if field.name == "provider" else "sk-secret"
        ui._save_login(ui.dialog)
        self.assertEqual(stored, {})              # nothing written yet
        self.assertEqual(len(self.async_jobs), 1)
        self.async_jobs[0][1]()
        self.assertEqual(stored, {"openai": "sk-secret"})

    def test_init_becomes_a_turn_rather_than_a_blocking_send(self):
        ui = self.make_tui()
        ui._dispatch_command("/init")
        self.assertEqual(self.calls, [])
        self.assertEqual(len(self.submitted), 1)
        self.assertIn("AGENTS.md", self.submitted[0])
        self.assertTrue(Path(self.dir, "haikode.json").exists())

    def test_a_custom_command_becomes_a_turn(self):
        commands = Path(self.dir, ".haikode", "commands")
        commands.mkdir(parents=True)
        Path(commands, "review.md").write_text("Review $ARGUMENTS carefully.")
        ui = self.make_tui()
        from haikode.commands import CommandRegistry
        registry = CommandRegistry(self.dir)
        ui.on_command = lambda line: self.calls.append(line) or "ok"
        ui._command_registry = lambda: registry
        ui._dispatch_command("/review the parser")
        self.assertEqual(self.calls, [])
        self.assertEqual(self.submitted, ["Review the parser carefully."])

    def test_a_turn_command_typed_mid_run_is_queued_not_dropped(self):
        ui = self.make_tui()
        ui.running = True
        ui._dispatch_command("/init")
        self.assertEqual(self.submitted, [])
        self.assertEqual(len(ui.queued), 1)
        self.assertIn("AGENTS.md", ui.queued[0])


class TUICommandPalette(TurnTestCase):
    """Drive the dialog through the same command bridge as main._start_tui."""

    def setUp(self):
        super().setUp()
        self.repl = self.make_repl()
        bridge = main_mod.CommandBridge(self.repl, tui_module.REPROVISION_COMMANDS)
        self.ui = tui_module.TUI(lambda: self.repl.agent, self.repl.config,
                                 self.dir, on_command=bridge,
                                 agent=self.repl.agent, turn=self.repl.turn)

    def choose(self, query, expected):
        self.ui._handle_key(16)  # ctrl+p
        for char in query:
            self.ui._handle_key(char)
        self.assertIsNotNone(self.ui.dialog.selected, query)
        self.assertEqual(self.ui.dialog.selected.id, expected)
        self.ui._handle_key(13)

    def escape(self):
        with patch.object(self.ui, "_peek_key", return_value=None):
            self.ui._handle_key(27)

    def test_favourite_shortcuts_cycle_in_both_directions_and_appear_in_help(self):
        self.ui.keymap = tui_module.keybind.Keymap.from_config({"keybinds": {
            "model_cycle_favorite": "f6", "model_cycle_favorite_reverse": "f7",
            "command_list": "f8"}})
        self.ui._handle_key(tui_module.curses.KEY_F6)
        self.assertIn("no favourite", self.ui.status_hint)
        catalog = self.ui._catalog()
        for name in ("a", "b", "c"):
            catalog.toggle_favourite("p/" + name)
        with patch.object(self.ui, "_current_model_id", return_value="p/b"), \
                patch.object(self.ui, "_reprovision") as switch:
            self.ui._handle_key(tui_module.curses.KEY_F6)
            self.assertEqual(self.ui.config.data["providers"]["p"]["model"], "a")
            self.ui._handle_key(tui_module.curses.KEY_F7)
            self.assertEqual(self.ui.config.data["providers"]["p"]["model"], "c")
            self.ui.running = True
            self.ui._handle_key(tui_module.curses.KEY_F6)
            self.assertEqual(switch.call_count, 2)
            self.assertIn("active turn", self.ui.status_hint)
        self.ui.running = False
        self.ui._open_help()
        rows = [item.title.split() for item in self.ui.dialog.select.items]
        self.assertIn(["f6", "Next", "favorite", "model"], rows)
        self.assertIn(["f8", "everything", "else"], rows)

    def test_defaults_are_live_alongside_tui_slash_and_custom_actions(self):
        self.repl.turn.run_turn(self.repl.agent, "earlier question")
        commands = Path(self.dir, ".haikode", "commands")
        commands.mkdir(parents=True)
        (commands / "Review.md").write_text("Review the parser.")
        self.repl.commands.load_custom()
        self.ui._dispatch_command("/palette")
        rows = self.ui.dialog.select.items
        ids = {row.id for row in rows if not row.disabled}
        self.assertTrue({row[0] for row in DEFAULT_COMMANDS} <= ids)
        self.assertTrue({"agent.list", "tool.expand", "app.redraw", "cmd.mcp",
                         "cmd.undo", "custom.Review"} <= ids)
        self.assertNotIn("cmd.new", ids)
        self.escape()
        with patch.object(self.ui, "_submit") as submit, \
                patch.object(self.repl, "send") as blocking_send:
            self.choose("/review", "custom.Review")
            blocking_send.assert_not_called()
            submit.assert_called_once_with("Review the parser.")

    def test_custom_command_cannot_turn_a_builtin_into_a_prompt(self):
        commands = Path(self.dir, ".haikode", "commands")
        commands.mkdir(parents=True)
        (commands / "login.md").write_text("This is a custom prompt.")
        self.repl.commands.load_custom()
        with patch.object(self.ui, "_submit") as submit:
            self.choose("login", "auth.login")
            submit.assert_not_called()
            self.assertEqual(self.ui.dialog.name, "login")

    def test_custom_rows_cannot_alias_screen_actions(self):
        commands = Path(self.dir, ".haikode", "commands")
        commands.mkdir(parents=True)
        for name in ("q", "New", "Exit", "palette", "Review"):
            (commands / (name + ".md")).write_text("Review this change.")
        self.repl.commands.load_custom()
        rows = [row.id for row in self.ui._build_palette().items()
                if row.id.startswith("custom.")]
        self.assertEqual(rows, ["custom.Review"])

    def test_provider_search_lists_providers_before_add(self):
        with patch.object(self.ui, "_load_providers_async"):
            self.choose("provider", "provider.list")
            self.assertEqual(self.ui.dialog.name, "providers")

    def test_session_and_provider_searches_keep_their_existing_targets(self):
        for query, target in (("session", "session.list"), ("resume", "session.list"),
                              ("resume session", "session.list"), ("save session", "session.list"),
                              ("conversation", "session.new"), ("switch provider", "provider.list")):
            with self.subTest(query=query):
                self.ui._open_commands()
                self.ui.dialog.set_text(query)
                self.assertEqual(self.ui.dialog.selected.id, target)
                self.escape()

    def test_unavailable_undo_cannot_run_farewell_when_a_turn_finishes(self):
        self.ui.running = True
        self.ui._open_commands()
        self.ui.dialog.set_text("undo")
        self.ui.running = False
        with patch.object(self.ui, "_run_async") as worker:
            self.ui._handle_key(13)
            worker.assert_not_called()
            self.assertFalse(self.ui._quit)

    def test_pasted_second_line_cannot_submit_the_draft_after_rename(self):
        self.ui.buffer = "draft"
        self.choose("rename session", "session.rename")
        self.ui._handle_key("x")
        self.ui._key_backlog = ["y", 13]
        with patch.object(self.ui, "_submit") as send:
            self.ui._handle_key(13)
            while self.ui._key_backlog:
                self.ui._handle_key(self.ui._read_key())
            send.assert_not_called()
        self.assertEqual(self.ui.buffer, "draft")

    def test_buffered_escape_return_cannot_submit_logout(self):
        self.choose("logout", "auth.logout")
        self.ui._handle_key("p")
        with patch.object(self.ui, "_peek_key", return_value=13), \
                patch.object(self.ui, "_run_async") as worker:
            self.ui._handle_key(27)
            worker.assert_not_called()

    def test_palette_search_keeps_focus_until_permission_can_be_shown(self):
        self.ui._open_commands()
        box, ready = {}, threading.Event()
        self.ui._pending.append((SimpleNamespace(), box, ready))
        def reject(request):
            self.assertIsNone(self.ui.dialog)
            self.ui._quit = True
            return "reject"
        with patch.object(self.ui, "_draw"), patch.object(self.ui, "_peek_key", return_value=None), \
                patch.object(self.ui, "_read_key", side_effect=["a", "y", 27]), \
                patch.object(self.ui, "_modal_permission", side_effect=reject):
            self.ui._loop()
        self.assertTrue(ready.is_set())
        self.assertEqual(box["answer"], "reject")

    def test_permission_waits_for_paste_to_end_before_taking_an_answer(self):
        ui = self.ui
        ui.buffer = "draft"
        with patch.object(ui, "_size", return_value=(32, 100)), \
                patch.object(ui, "_draw"), patch.object(ui, "_draw_box"), \
                patch.object(ui, "_addstr"), patch.object(ui, "_refresh"), \
                patch.object(tui_module.curses, "curs_set"):
            for decision, answer in (("r", "reject"), ("o", "once"), ("a", "always")):
                keys = ["a", "y", 13, None, "o", 13, None, None, None, decision]
                with patch.object(ui, "_read_key", side_effect=keys) as read:
                    self.assertEqual(ui._modal_permission(SimpleNamespace()), answer)
                    self.assertEqual(read.call_count, len(keys))
                    self.assertEqual(ui.buffer, "draft")

    def test_failed_logout_does_not_start_a_new_session(self):
        self.repl.turn.run_turn(self.repl.agent, "hello")
        with patch.object(self.repl.config, "clear_api_key", side_effect=OSError("disk full")), \
                patch.object(threading.Thread, "start", threading.Thread.run), \
                patch.object(self.ui, "agent_factory") as factory:
            self.ui._dispatch_command("/logout p")
            self.ui._pump()
            factory.assert_not_called()
            self.assertIn("disk full", self.ui.transcript.entries[-1].text)

    def test_yolo_toggle_preserves_the_original_auto_approval_setting(self):
        for original in (False, True):
            self.repl.permissions.auto_approve = original
            self.choose("/yolo", "cmd.yolo")
            self.assertTrue(self.repl.permissions.yolo)
            self.choose("/yolo", "cmd.yolo")
            self.assertFalse(self.repl.permissions.yolo)
            self.assertEqual(self.repl.permissions.auto_approve, original)

    def test_palette_invokes_the_matching_screen_actions(self):
        for action, handler in (
                ("session.new", "_new_session"),
                ("session.list", "_open_sessions"),
                ("model.cycle_recent", "_cycle_recent_next"),
                ("provider.add", "_open_add_provider"),
                ("status.view", "_open_status"),
                ("reasoning.toggle", "_toggle_reasoning"),
                ("app.exit", "_quit_app")):
            with self.subTest(action=action), patch.object(self.ui, handler) as run:
                self.ui._build_palette().run(action)
                run.assert_called_once_with()

    def test_compact_uses_a_worker_and_cannot_be_orphaned(self):
        with patch.object(self.ui, "_run_async") as worker, \
                patch.object(self.repl, "handle_command", return_value="summary") as run:
            self.choose("compact session", "session.compact")
            run.assert_not_called()
            self.assertFalse(worker.call_args.kwargs["cancellable"])
            _, work, done = worker.call_args.args
            done(work())
            run.assert_called_once_with("/compact")
            self.assertEqual(self.ui.transcript.entries[-1].text, "summary")

    def test_standalone_palette_does_not_offer_unusable_commands(self):
        ui = tui_module.TUI(lambda: None, config=None, cwd=self.dir)
        rows = {row.id for row in ui._build_palette().items() if not row.disabled}
        self.assertIn("help.show", rows)
        self.assertTrue(rows.isdisjoint({
            "session.rename", "session.export", "session.compact",
            "provider.default", "auth.login", "auth.logout",
            "permission.list", "tool.list", "todo.list"}))

    def test_reports_export_and_undo_reach_the_active_session(self):
        edited = Path(self.dir, "edited.txt")
        edited.write_text("after the run\n")
        agent = self.repl.agent
        agent.edited = edited
        agent.permissions = self.repl.permissions
        agent.tools = {"read": SimpleNamespace(description="Read a file")}
        self.repl.turn.run_turn(agent, "earlier question")
        agent.ctx.todos = [{"content": "check the parser", "status": "pending"}]
        for query, action, expected in (
                ("permissions", "permission.list", "(default)"),
                ("tools", "tool.list", "Read a file"),
                ("todos", "todo.list", "check the parser"),
                ("export session", "session.export", "earlier question"),
                ("undo message", "session.undo", "Reverted:")):
            with self.subTest(query=query):
                self.choose(query, action)
                self.assertIsNone(self.ui.dialog)
                self.assertIn(expected, self.ui.transcript.entries[-1].text)
        self.assertEqual(edited.read_text(), "before the run\n")

    def test_both_undo_entries_recheck_persistence_at_submit(self):
        undo = {"session.undo", "cmd.undo"}
        registry = self.ui._build_palette()
        self.assertTrue(undo.isdisjoint(row.id for row in registry.items()))
        self.repl.turn.run_turn(self.repl.agent, "hello")
        self.assertTrue(undo <= {row.id for row in registry.items()})
        self.repl.turn.persistence_error = "disk full"
        self.assertTrue(undo.isdisjoint(row.id for row in registry.items()))
        for action in undo:
            with self.assertRaises(CommandUnavailable):
                registry.run(action)

    def test_undo_of_a_text_only_turn_keeps_the_live_history_in_sync(self):
        agent = self.repl.agent
        self.repl.turn.run_turn(agent, "first")
        self.repl.turn.run_turn(agent, "second")
        self.choose("undo message", "session.undo")
        self.assertEqual([m.content for m in self.only_session().messages],
                         ["first", "done"])
        self.assertEqual([m.content for m in agent.messages], ["first", "done"])
        self.assertIn("Reverted", self.ui.transcript.entries[-1].text)

    def test_resumed_undo_stops_at_each_turn_before_restoring_files(self):
        path = Path(self.dir, "edited.txt")
        path.write_text("after")
        agent = self.repl.agent
        agent.edited = path
        self.repl.turn.run_turn(agent, "edit")
        agent.edited = None
        agent.ctx.modified_files.clear()
        for question in ("first", "second", "third"):
            self.repl.turn.run_turn(agent, question)
        self.repl.session = self.only_session()
        for remaining in (3, 2, 1):
            self.choose("undo message", "session.undo")
            self.assertEqual(len(self.only_session().messages), 2 * remaining)
            self.assertEqual(len(agent.messages), 2 * remaining)
            self.assertEqual(path.read_text(), "after")
        self.choose("undo message", "session.undo")
        self.assertEqual(path.read_text(), "before the run\n")
        self.assertNotIn("session.undo", {row.id for row in self.ui._build_palette().items()})

    def test_new_session_drops_base_and_agent_permission_grants(self):
        self.repl.agent.permissions = Permissions()
        for permissions in (self.repl.permissions, self.repl.agent.permissions):
            permissions.grant_always("write", ["file.txt"])
        self.repl.new_conversation()
        self.assertEqual(self.repl.permissions.session_grants(), {})
        self.assertEqual(self.repl.agent.permissions.session_grants(), {})

    def test_active_turn_blocks_undo_from_palette_shortcut_and_prompt(self):
        self.repl.turn.run_turn(self.repl.agent, "hello")
        registry = self.ui._build_palette()
        self.ui.running = True
        for action in ("session.undo", "cmd.undo"):
            with self.assertRaises(CommandUnavailable):
                registry.run(action)
        self.ui._handle_key(24)  # ctrl+x
        self.ui._handle_key("u")
        self.ui._dispatch_command("/undo")
        self.assertEqual(len(self.only_session().messages), 2)

    def test_rename_can_be_cancelled_then_submitted_without_losing_draft(self):
        self.repl.turn.run_turn(self.repl.agent, "hello")
        self.ui.buffer, self.ui.cursor = "draft", 2
        title = self.repl.session.title
        self.choose("rename session", "session.rename")
        self.ui._handle_key("a")
        self.escape()
        self.assertEqual(self.ui.dialog.selected.id, "session.rename")
        self.assertEqual(self.repl.session.title, title)
        self.ui._handle_key(13)
        for char in "new title":
            self.ui._handle_key(char)
        self.ui._handle_key(13)
        self.assertIsNone(self.ui.dialog)
        self.assertEqual(self.repl.session.title, "new title")
        self.assertEqual((self.ui.buffer, self.ui.cursor), ("draft", 2))

    def test_two_buffered_escapes_back_out_of_form_and_palette(self):
        self.ui.buffer, self.ui.cursor = "draft", 2
        self.choose("rename session", "session.rename")
        # Both Esc presses can arrive in one terminal read. The second
        # belongs to the palette, which sits underneath the form.
        with patch.object(self.ui, "_peek_key", side_effect=[27, None]):
            self.ui._handle_key(27)
            self.assertEqual(self.ui.dialog.name, "commands")
            self.ui._handle_key(self.ui._read_key())
        self.assertIsNone(self.ui.dialog)
        self.assertEqual((self.ui.buffer, self.ui.cursor), ("draft", 2))

    def test_short_rename_search_prompts_without_creating_a_session(self):
        for query in ("rename", "/rename"):
            self.ui._handle_key(16)
            for key in query:
                self.ui._handle_key(key)
            self.ui._handle_key(13)
            self.assertIsInstance(self.ui.dialog, tui_module.FormDialog)
            self.escape()
            self.escape()
            self.assertIsNone(self.repl.session)

    def test_two_escapes_at_palette_root_keep_the_draft(self):
        self.ui.buffer = "draft"
        self.ui._handle_key(16)
        with patch.object(self.ui, "_peek_key", return_value=27):
            self.ui._handle_key(27)
        self.assertIsNone(self.ui.dialog)
        self.assertFalse(self.ui._key_backlog)
        self.assertEqual(self.ui.buffer, "draft")

    def test_busy_update_blocks_forms_and_provider_changes(self):
        self.ui._busy_label = "update"
        self.ui._busy_cancellable = False
        self.choose("rename session", "session.rename")
        self.assertIsNone(self.ui.dialog)
        with patch("haikode.models.set_default") as save:
            self.ui._select_provider(SimpleNamespace(value="other"))
            save.assert_not_called()

    def test_no_session_or_route_change_under_an_active_turn(self):
        self.ui.running = True
        with patch.object(self.ui, "_run_async") as worker, \
                patch("haikode.models.set_default") as save:
            self.ui._resume_session(SimpleNamespace(value="other"))
            self.ui._dispatch_command("/fork")
            self.ui.config.data["providers"]["chatgpt"] = {"oauth_provider": "chatgpt"}
            self.ui._dispatch_command("/login chatgpt")
            self.ui._select_provider(SimpleNamespace(value="other"))
            self.ui._select_model(SimpleNamespace(value="other/model"))
            self.ui._cycle_recent(1)
            worker.assert_not_called()
            save.assert_not_called()
        self.assertIn("active turn", self.ui.status_hint)

    def test_no_new_session_or_agent_switch_mid_turn(self):
        self.ui.running = True
        self.ui.queued = ["follow up"]
        with patch.object(self.ui, "agent_factory") as factory, \
                patch.object(self.repl, "handle_command") as run:
            self.choose("new session", "session.new")
            self.choose("/build", "cmd.build")
            self.ui._dispatch_command("/agent plan")
            factory.assert_not_called()
            run.assert_not_called()
            self.assertTrue(self.ui.running)
            self.assertEqual(self.ui.queued, ["follow up"])

    def test_agent_label_tracks_slash_switch_after_picker_selection(self):
        self.ui.agent_name = "plan"
        self.ui.agent.agent_name = "build"
        self.ui._finish_command("/build", "switched")
        self.assertEqual(self.ui._agent_label(), "build")

    def test_active_turn_keeps_its_session_during_compact_and_archive(self):
        self.ui.running = True
        with patch.object(self.ui, "_run_async") as worker, \
                patch.object(self.repl, "handle_command") as run:
            self.choose("compact session", "session.compact")
            self.choose("/archive", "cmd.archive")
            run.assert_not_called()
            worker.assert_not_called()
            self.assertIn("active turn", self.ui.status_hint)

    def test_typed_login_keeps_direct_device_sign_in_for_active_provider(self):
        self.repl.config.data["providers"]["p"]["oauth_provider"] = "chatgpt"
        with patch.object(self.ui, "_open_device_login") as start:
            self.ui._dispatch_command("/login")
            start.assert_called_once_with("p")
            self.choose("login", "auth.login")
            self.assertEqual(self.ui.dialog.name, "login")
            start.assert_called_once()

    def test_login_validates_provider_then_uses_its_auth_method(self):
        self.repl.config.data["providers"]["chatgpt"] = {"oauth_provider": "chatgpt"}
        with patch.object(self.ui, "_run_async") as worker:
            self.choose("login", "auth.login")
            form = self.ui.dialog
            self.ui._handle_key(13)
            self.assertEqual(form.field.kind, "secret")
            self.ui._handle_key(9)
            form.field.value = "unknown"
            form.fields[1].value = "test-key"
            self.ui._handle_key(13)
            self.assertIs(self.ui.dialog, form)
            self.assertEqual(form.message, "unknown provider")
            worker.assert_not_called()
            form.field.value = "chatgpt"
            form.fields[1].value = ""
            self.ui._handle_key(13)
            self.assertIsInstance(self.ui.dialog, tui_module.DeviceDialog)
            self.assertEqual(self.ui.dialog.provider, "chatgpt")
            worker.assert_called_once()

    def test_device_login_keeps_conversation_and_finishes_saving_on_escape(self):
        self.repl.turn.run_turn(self.repl.agent, "hello")
        with patch.object(threading.Thread, "start", threading.Thread.run), \
                patch("haikode.oauth.OAuthStore.for_config") as store, \
                patch("haikode.oauth.begin_device_authorization", return_value={"code": "test"}), \
                patch("haikode.oauth.poll_device_authorization", return_value={"access": "test"}), \
                patch.object(self.ui, "agent_factory") as factory:
            store.return_value.set.side_effect = lambda *_: self.escape()
            self.ui._open_device_login("chatgpt")
            self.ui._pump()
            store.return_value.set.assert_called_once_with("chatgpt", {"access": "test"})
            self.assertEqual(self.ui.dialog.state, "done")
            factory.assert_not_called()

    def test_escape_discards_a_queued_device_approval(self):
        with patch.object(threading.Thread, "start", threading.Thread.run), \
                patch("haikode.oauth.OAuthStore.for_config") as store, \
                patch("haikode.oauth.poll_device_authorization", return_value={"access": "test"}):
            dialog = tui_module.DeviceDialog("chatgpt")
            dialog.state = "waiting"
            self.ui._open_dialog(dialog)
            self.ui._poll_device_login(dialog, {})
            self.escape()  # Approval arrived, but the screen has not accepted it.
            self.ui._pump()
            store.return_value.set.assert_not_called()
            self.assertIsNone(self.ui.dialog)

    def test_logout_drops_the_live_api_key_and_keeps_the_conversation(self):
        config = self.make_config()
        config.data["providers"]["p"].update(requires_key=True, api_key="test")
        with patch.dict(os.environ, {"HAI_DISABLE_KEYSTORE": "1"}):
            repl = repl_mod.REPL(config, cwd=self.dir)
            self.addCleanup(repl.turn.close)
            repl.agent.messages = [Msg(role="user", content="hello")]
            self.assertEqual(repl.agent.provider.api_key, "test")
            repl.handle_command("/logout p")
            self.assertFalse(repl.agent.provider.api_key)
            self.assertEqual(repl.agent.messages[0].content, "hello")
            config.data["providers"]["p"]["key_env"] = "HAIKODE_TEST_ENV_KEY"
            with patch.dict(os.environ, {"HAIKODE_TEST_ENV_KEY": "temporary"}):
                self.assertIn("environment key", repl.handle_command("/logout p"))
                self.assertEqual(repl.agent.provider.api_key, "temporary")

    def test_no_login_without_config_even_via_slash_entry(self):
        self.ui.config = None
        ids = {i.id for i in self.ui._build_palette().items() if not i.disabled}
        self.assertTrue(ids.isdisjoint({"cmd.login", "auth.login"}))

    def test_auth_uses_the_masked_form_and_requires_a_logout_target(self):
        self.choose("login", "auth.login")
        self.assertEqual(self.ui.dialog.fields[-1].kind, "secret")
        self.escape()
        self.escape()
        with patch.object(self.ui, "_run_command_async") as worker:
            self.choose("logout", "auth.logout")
            self.escape()
            self.escape()
            self.choose("/logout", "cmd.logout")
            self.ui._handle_key(13)
            self.ui._handle_key("z")
            self.ui._handle_key(13)
            worker.assert_not_called()
            self.assertEqual(self.ui.dialog.message, "unknown provider")
            self.ui._handle_key(21)  # ctrl+u clears the field
            self.ui._handle_key("p")
            self.ui._handle_key(13)
            worker.assert_called_once_with("/logout p")
            self.assertIsNone(self.ui.dialog)

    def test_default_provider_uses_existing_picker_and_saves_only_on_submit(self):
        config = self.repl.config
        config.data["providers"]["other"] = dict(config.data["providers"]["p"])
        with patch.object(self.ui, "_load_providers_async"), \
                patch.object(self.ui, "_reprovision") as switch:
            self.choose("set default provider", "provider.default")
            self.assertEqual(self.ui.dialog.name, "providers")
            self.escape()
            self.assertEqual(config.data["default_provider"], "p")
            self.ui._handle_key(13)
            self.ui._on_dialog_data(("providers", self.ui._dialog_serial,
                                     [{"name": "other"}]))
            self.ui._handle_key(13)
            self.assertEqual(config.data["default_provider"], "other")
            switch.assert_called_once_with("other")

    def test_fallback_hints_only_show_keys_that_reach_prompt_handling(self):
        self.ui.keymap = tui_module.keybind.Keymap.from_config({"keybinds": {
            "session_rename": "ctrl+o", "leader": "ctrl+l"}})
        registry = self.ui._build_palette()
        self.assertEqual(registry.get("session.rename").keys, "ctrl+o")
        self.assertEqual(registry.get("tool.expand").keys, "")
        self.assertEqual(registry.get("app.redraw").keys, "")
        self.assertEqual(registry.get("reasoning.toggle").keys, "ctrl+r")
        before = self.ui.opts.show_reasoning
        self.ui._handle_key(18)
        self.assertNotEqual(self.ui.opts.show_reasoning, before)

    def test_hints_skip_shadowed_shortcuts_and_unbound_leaders(self):
        self.ui.keymap = tui_module.keybind.Keymap.from_config({"keybinds": {
            "leader": "none", "display_thinking": "ctrl+r",
            "model_list": "ctrl+a,f3"}})
        registry = self.ui._build_palette()
        self.assertEqual(registry.get("session.rename").keys, "ctrl+r")
        self.assertEqual(registry.get("reasoning.toggle").keys, "")
        self.assertEqual(registry.get("provider.list").keys, "ctrl+a")
        self.assertEqual(registry.get("model.list").keys, "f3")
        self.assertEqual(registry.get("session.new").keys, "")
        self.assertEqual(registry.get("help.show").keys, "f1")

    def test_hints_follow_rebindings_and_ctrl_r_still_renames(self):
        self.ui.buffer = "draft"
        self.ui._handle_key(18)
        self.assertEqual(self.ui.dialog.name, "rename")
        self.escape()
        self.assertEqual(self.ui.buffer, "draft")
        registry = self.ui._build_palette()
        self.assertEqual(registry.get("session.rename").keys, "ctrl+r")
        self.assertEqual(registry.get("reasoning.toggle").keys, "")
        self.ui.keymap = tui_module.keybind.Keymap.from_config({"keybinds": {
            "leader": "ctrl+b", "session_rename": "none",
            "display_thinking": "f4", "tool_details": "f5"}})
        registry = self.ui._build_palette()
        self.assertEqual(registry.get("session.rename").keys, "")
        self.assertEqual(registry.get("session.undo").keys, "ctrl+b u")
        self.assertEqual(registry.get("reasoning.toggle").keys, "f4")
        self.assertEqual(registry.get("tool.expand").keys, "f5")


class AsyncCommandsAreCancellable(TurnTestCase):
    def make_tui(self):
        ui = tui_module.TUI(lambda: None, config=None, cwd=self.dir,
                            turn=self.controller())
        ui.agent = StubAgent()
        return ui

    def test_a_result_reaches_the_main_thread(self):
        ui = self.make_tui()
        done = []
        ui._run_async("keys", lambda: "the answer", done.append)
        for _ in range(200):
            ui._pump()
            if done:
                break
            import time
            time.sleep(0.01)
        self.assertEqual(done, ["the answer"])
        self.assertEqual(ui._busy_label, "")

    def test_a_cancelled_result_is_dropped(self):
        ui = self.make_tui()
        done = []
        ui._run_async("keys", lambda: "the answer", done.append)
        ui._cancel_async()
        for _ in range(20):
            ui._pump()
            import time
            time.sleep(0.005)
        self.assertEqual(done, [])
        self.assertEqual(ui.status_hint, "cancelled")

    def test_package_install_cannot_be_orphaned_as_if_it_were_cancelled(self):
        ui = self.make_tui()
        release = threading.Event()
        done = []

        def install():
            release.wait(2)
            return "installed"

        ui._run_async("update", install, done.append, cancellable=False)
        ui._cancel_async()
        self.assertEqual(ui._busy_label, "update")
        self.assertIn("still running", ui.status_hint)

        release.set()
        for _ in range(200):
            ui._pump()
            if done:
                break
            import time
            time.sleep(0.01)
        self.assertEqual(done, ["installed"])
        self.assertEqual(ui._busy_label, "")

    def test_input_is_preserved_while_package_install_is_running(self):
        ui = self.make_tui()
        ui._busy_label = "update"
        ui._busy_cancellable = False
        ui.buffer = "do not lose this"
        ui.cursor = len(ui.buffer)

        ui._on_enter()

        self.assertEqual(ui.buffer, "do not lose this")
        self.assertIn("still running", ui.status_hint)

    def test_normal_quit_is_blocked_while_pkgman_is_running(self):
        ui = self.make_tui()
        ui._busy_label = "update"
        ui._busy_cancellable = False

        ui._begin_quit()

        self.assertFalse(ui._quit)
        self.assertIn("still running", ui.status_hint)

    def test_a_failing_worker_becomes_a_transcript_error(self):
        ui = self.make_tui()

        def boom():
            raise RuntimeError("keystore timed out")

        ui._run_async("keys", boom)
        for _ in range(200):
            ui._pump()
            if any(e.kind == "error" for e in ui.transcript.entries):
                break
            import time
            time.sleep(0.01)
        self.assertTrue(any("keystore timed out" in e.text
                            for e in ui.transcript.entries))


class ProviderDialogDoesNotBlock(TurnTestCase):
    """catalog.providers() can run a five-second keystore probe per provider."""

    def test_the_dialog_opens_before_the_catalogue_is_read(self):
        ui = tui_module.TUI(lambda: None, config=None, cwd=self.dir,
                            turn=self.controller())
        loaded = []

        class SlowCatalog:
            def providers(self_inner):
                loaded.append(True)
                return [{"name": "openai", "auth": "key", "model": "gpt-4o"}]

        ui._catalog = lambda: SlowCatalog()
        ui._load_providers_async = lambda catalog: None   # never fires here
        ui._open_providers()
        self.assertIsNotNone(ui.dialog)
        self.assertEqual(ui.dialog.name, "providers")
        self.assertEqual(loaded, [])

    def test_picking_a_provider_rebuilds_off_the_curses_thread(self):
        """The rebuild re-resolves credentials — a keystore subprocess."""
        ui = tui_module.TUI(lambda: None, config=None, cwd=self.dir,
                            turn=self.controller())
        calls, jobs = [], []
        ui.on_command = lambda line: calls.append(line) or "ok"
        ui._run_async = lambda label, work, done, **opts: jobs.append(
            (label, work, done, opts))
        ui._reprovision("openai")
        self.assertEqual(calls, [])
        self.assertEqual(len(jobs), 1)
        self.assertFalse(jobs[0][3]["cancellable"])
        jobs[0][1]()
        self.assertEqual(calls, ["/provider openai"])

    def test_the_rows_arrive_through_the_dialog_queue(self):
        ui = tui_module.TUI(lambda: None, config=None, cwd=self.dir,
                            turn=self.controller())

        class Catalog:
            def providers(self_inner):
                return [{"name": "openai", "auth": "key", "model": "gpt-4o"}]

        ui._catalog = lambda: Catalog()
        ui._open_providers()
        for _ in range(200):
            ui._pump()
            if ui.dialog.select.items:
                break
            import time
            time.sleep(0.01)
        self.assertTrue(any("openai" in (item.title or "")
                            for item in ui.dialog.select.items))


if __name__ == "__main__":
    unittest.main()
