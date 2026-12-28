"""Provider-neutral parallel tasks and session controls."""
import os
import tempfile
import threading
import unittest
from unittest.mock import patch

from haikode.agent import Agent
from haikode.config import Config
from haikode.main import build_parser, build_repl
from haikode.providers.anthropic import AnthropicProvider
from haikode.providers.gemini import GeminiProvider
from haikode.providers.openai_compat import OpenAICompatProvider
from haikode.providers.subscription import (ChatGPTSubscriptionProvider,
                                            SuperGrokSubscriptionProvider)
from haikode.schema import CompletionChunk, ToolAborted, ToolCall


def batch(count):
    return ToolCall("batch", "parallel_tasks",
                    {"tasks": [{"prompt": "item %d" % i, "files": []} for i in range(count)]})


class ParallelTests(unittest.TestCase):
    def test_queue_and_isolation_across_provider_families(self):
        for client in (OpenAICompatProvider("http://localhost", name="local"),
                       GeminiProvider(), AnthropicProvider(),
                       SuperGrokSubscriptionProvider(None), ChatGPTSubscriptionProvider(None)):
            with self.subTest(provider=client.name):
                parent = Agent(client, "selected-model")
                self.assertFalse(parent.parallel_available())
                parent.parallel_limit = 3
                barrier = threading.Barrier(3, timeout=5)
                workers = []
                active = []
                lock = threading.Lock()

                def stream(worker, messages, tools, model, max_tokens):
                    self.assertEqual(model, parent.model)
                    self.assertEqual(worker.name, client.name)
                    self.assertEqual(getattr(worker, "reasoning_effort", None),
                                     getattr(client, "reasoning_effort", None))
                    self.assertNotIn("parallel_tasks", [s.name for s in tools])
                    with lock:
                        workers.append(worker)
                        self.assertLessEqual(parent.ctx.activity["agents"], 3)
                    barrier.wait()
                    active.append(threading.get_ident())
                    yield CompletionChunk(text=messages[-1].content, usage={"output": 2})

                with patch.object(type(client), "stream", stream):
                    report = parent._run_tool(batch(9), None)
                self.assertEqual(len(set(workers)), 9)
                self.assertNotIn(client, workers)
                self.assertEqual(len(set(active)), 3)
                self.assertEqual(parent.usage.run.output_tokens, 18)
                self.assertEqual([s for s in report.content.splitlines() if s.startswith("item")],
                                 ["item %d" % i for i in range(9)])
                self.assertFalse(parent.ctx.activity_detail)

    def test_abort_does_not_start_queued_requests(self):
        parent = Agent(GeminiProvider(), "selected")
        parent.parallel_limit = 2
        started = []
        gate = threading.Barrier(2, timeout=5)

        def stream(worker, messages, tools, model, max_tokens):
            started.append(worker)
            gate.wait()
            parent.abort()
            return iter(())

        with patch.object(GeminiProvider, "stream", stream), self.assertRaises(ToolAborted):
            parent._run_tool(batch(12), None)
        self.assertEqual(len(started), 2)
        self.assertEqual(parent.ctx.activity["agents"], 0)

    def test_session_setting_survives_rebuild_and_can_restore_user_default(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(
                os.environ, HAIKODE_CONFIG_DIR=root, HAI_DISABLE_KEYSTORE="1"):
            config = Config(os.path.join(root, "config.json"))
            config.data["parallel_agents"] = 5
            args = build_parser().parse_args(["--parallel", "7", "-p", "ollama"])
            repl = build_repl(config, args, root)
            try:
                self.assertIn("7 concurrent", repl.handle_command("/parallel"))
                repl.handle_command("/parallel 12")
                repl._rebuild_agent()
                self.assertEqual(repl.agent.parallel_workers, 12)
                self.assertIn("[error]", repl.handle_command("/parallel -1"))
                self.assertEqual(repl.agent.parallel_workers, 12)
                repl.handle_command("/parallel off")
                self.assertFalse(repl.agent.parallel_available())
                repl.handle_command("/parallel auto")
                self.assertEqual(repl.agent.parallel_workers, 5)
            finally:
                repl.turn.close()

    def test_ultra_respects_explicit_opt_out_and_limit(self):
        client = ChatGPTSubscriptionProvider(None, effort_lookup=lambda m: ["max", "ultra"])
        agent = Agent(client, "test")
        agent.set_reasoning_effort("ultra")
        self.assertEqual(agent.parallel_workers, 2)
        agent.parallel_limit = 0
        self.assertFalse(agent.parallel_available())
        agent.parallel_limit = 10
        agent.set_reasoning_effort("max")
        self.assertEqual(agent.parallel_workers, 10)
