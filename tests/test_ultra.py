"""End-to-end tests for the opt-in parallel research mode."""
import json
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from haikode.agent import Agent
from haikode.permission import Permissions
from haikode.providers.subscription import ChatGPTSubscriptionProvider
from haikode.schema import CompletionChunk, ToolCall

MODEL = "gpt-6.3-astra"
LEVELS = ["low", "medium", "high", "xhigh", "max", "ultra", "persistent"]
TASKS = {"tasks": [{"prompt": "Check parsing", "files": []},
                   {"prompt": "Check output", "files": []}]}


def client(levels=LEVELS):
    return ChatGPTSubscriptionProvider(None, effort_lookup=lambda _: levels)


def call(name="parallel_tasks", args=TASKS):
    return CompletionChunk(tool_call_delta={"index": 0, "id": "pair",
                           "name": name, "arguments": json.dumps(args)})


class UltraTests(unittest.TestCase):
    def agent(self, **kwargs):
        agent = Agent(client(), MODEL, **kwargs)
        agent.set_reasoning_effort("ultra")
        return agent

    def test_real_agents_overlap_isolate_and_account_in_input_order(self):
        parent = self.agent()
        gate = threading.Barrier(2, timeout=5)
        sessions = set()
        seen = []
        events = []
        def stream(provider, messages, tools, model, max_tokens):
            names = {s.name for s in tools}
            if provider is parent.provider:
                seen.append((names, messages))
                if len(seen) == 1:
                    yield call()
                else:
                    yield CompletionChunk(text="Combined", usage={"output": 5})
                return
            sessions.add(provider.session_id)
            self.assertIs(provider.abort, parent.abort_event)
            self.assertEqual(provider.reasoning_effort, "max")
            self.assertEqual(model, MODEL)
            self.assertEqual(names, {"glob", "grep", "read", "list"})
            self.assertEqual([m.role for m in messages], ["system", "user"])
            gate.wait()
            yield CompletionChunk(text=messages[-1].content, usage={"output": 3})

        with patch.object(ChatGPTSubscriptionProvider, "stream", stream):
            self.assertEqual(parent.run("Review", on_event=lambda k,p: events.append(k)),
                             "Combined")
        self.assertEqual(len(sessions), 2)
        self.assertNotIn(parent.provider.session_id, sessions)
        self.assertIn("parallel_tasks", seen[0][0])
        self.assertIn("parallel_tasks", seen[0][1][0].content)
        self.assertNotIn("parallel_tasks", seen[1][0])
        self.assertEqual([m.role for m in parent.messages],
                         ["user", "assistant", "tool", "assistant"])
        result = parent.messages[2]
        self.assertEqual(result.tool_call_id, "pair")
        self.assertLess(result.content.index("Check parsing"), result.content.index("Check output"))
        self.assertEqual(parent.usage.run.output_tokens, 11)
        self.assertEqual(parent.usage.latest.output_tokens, 5)
        self.assertEqual(parent.ctx.activity["agents"], 0)
        self.assertIn("tool_result", events)

    def test_cancellation_reaches_both_and_closes_pair(self):
        parent = self.agent()
        gate = threading.Barrier(2, timeout=5)
        def stream(provider, messages, tools, model, max_tokens):
            if provider is parent.provider:
                yield call()
                return
            gate.wait()
            parent.abort()
            self.assertTrue(provider.abort.is_set())
        with patch.object(ChatGPTSubscriptionProvider, "stream", stream):
            parent.run("Review")
        self.assertTrue(parent.abort_event.is_set())
        self.assertEqual(parent.messages[-1].tool_call_id, "pair")
        self.assertIn("Aborted", parent.messages[-1].content)
        self.assertEqual(parent.ctx.activity["agents"], 0)

    def test_no_delegation_when_disabled_denied_or_unrequested(self):
        disabled = self.agent(tool_names=["task", "read"])
        normal = Agent(client(), MODEL)
        normal.set_reasoning_effort("max")
        denied = self.agent(permissions=Permissions(asker=lambda req: "reject"))
        with patch.object(denied.permissions, "decide", return_value="deny"), \
                patch.object(ChatGPTSubscriptionProvider, "stream") as stream:
            for agent in (normal, disabled, denied):
                result = agent._run_tool(ToolCall("blocked", "parallel_tasks", TASKS), None)
                self.assertEqual(result.tool_call_id, "blocked")
            stream.assert_not_called()

    def test_wire_effort_and_capabilities(self):
        provider = client()
        provider.set_reasoning_effort("ultra", MODEL)
        with patch.object(provider, "_headers", return_value={}), \
                patch("haikode.providers.subscription.sse_json_events",
                      return_value=iter(())) as events:
            list(provider.stream([], [], MODEL, 10))
        self.assertEqual(events.call_args.args[1]["reasoning"]["effort"], "max")
        self.assertEqual(provider.reasoning_effort, "ultra")
        self.assertNotIn("ultra", client(["max"]).reasoning_efforts(MODEL))
        self.assertNotIn("ultra", client(["ultra"]).reasoning_efforts(MODEL))
        self.assertNotIn("persistent", provider.reasoning_efforts(MODEL))

    def test_failure_preserves_sibling_and_consumes_only_one_batch(self):
        parent = self.agent(tool_names=["task", "parallel_tasks", "read", "bash", "edit"])
        def stream(provider, messages, tools, model, max_tokens):
            self.assertEqual([s.name for s in tools], ["read"])
            if messages[-1].content == TASKS["tasks"][0]["prompt"]:
                raise RuntimeError("private transport details")
            yield CompletionChunk(text="Second report")
        with patch.object(ChatGPTSubscriptionProvider, "stream", stream):
            report = parent._run_tool(call_pair("1"), None)
            refused = parent._run_tool(call_pair("2"), None)
        self.assertIn("Worker failed", report.content)
        self.assertNotIn("private transport", report.content)
        self.assertIn("Second report", report.content)
        self.assertNotIn("Second report", refused.content)
        self.assertEqual(parent.ctx.activity["agents"], 0)

    def test_permission_ask_can_block_entire_pair(self):
        requests = []
        policy = Permissions(asker=lambda req: requests.append(req) or "reject")
        parent = self.agent(permissions=policy)
        with patch.object(policy, "decide", return_value="ask"), \
                patch.object(ChatGPTSubscriptionProvider, "stream") as stream:
            result = parent._run_tool(call_pair("1"), None)
        self.assertTrue(result.display["denied"])
        self.assertEqual([req.key for req in requests], ["task"])
        stream.assert_not_called()

    def test_worker_reads_respect_permissions_and_do_not_unlock_parent_writes(self):
        with tempfile.TemporaryDirectory() as root:
            Path(root, "test.txt").write_text("readable")
            Path(root, "private.txt").write_text("keep out")
            rules = {"read": {"*": "allow", "*private.txt": "deny"}}
            policy = Permissions(config=SimpleNamespace(data={"permission": rules}))
            parent = self.agent(cwd=root, permissions=policy)

            def stream(provider, messages, tools, model, max_tokens):
                if messages[-1].role == "user":
                    path = "test.txt" if messages[-1].content == TASKS["tasks"][0]["prompt"] else "private.txt"
                    yield call("read", {"filePath": path})
                else:
                    yield CompletionChunk(text=messages[-1].content)

            with patch.object(ChatGPTSubscriptionProvider, "stream", stream):
                report = parent._run_tool(call_pair("1"), None)
            self.assertIn("readable", report.content)
            self.assertNotIn("keep out", report.content)
            self.assertIn("denied", report.content.lower())
            self.assertFalse(parent.ctx.read_files)

    def test_pair_is_available_again_on_a_new_turn(self):
        parent = self.agent()
        def stream(provider, messages, tools, model, max_tokens):
            if provider is parent.provider and messages[-1].role == "user":
                self.assertIn("parallel_tasks", [s.name for s in tools])
                yield call()
            else:
                yield CompletionChunk(text="Done")
        with patch.object(ChatGPTSubscriptionProvider, "stream", stream):
            for i in range(2):
                parent.run("Review")
                self.assertEqual(parent.messages[-2].content.count("Done"), 2)

    def test_simple_turn_does_not_launch_agents_or_pollute_the_cached_prompt(self):
        parent = self.agent()
        with patch.object(parent.provider, "stream",
                          side_effect=lambda *a: iter([CompletionChunk(text="Hi")])) as stream:
            self.assertEqual(parent.run("Hello"), "Hi")
            parent.set_reasoning_effort("high")
            self.assertEqual(parent.run("Hello"), "Hi")
        self.assertEqual(stream.call_count, 2)
        self.assertNotIn("parallel_tasks", stream.call_args.args[0][0].content)
        self.assertNotIn("parallel_tasks", [s.name for s in stream.call_args.args[1]])


def call_pair(call_id):
    return ToolCall(call_id, "parallel_tasks", dict(TASKS))
