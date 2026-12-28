"""ChatGPT model discovery through the desktop bridge and terminal runtime."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from haikode import configtool
from haikode.models import ModelCatalog
from haikode.repl import REPL
from haikode.runtime import build_provider
from haikode.config import Config

ASTRA = "gpt-6.3-astra"


def listing(*levels):
    return {"models": [
        {"slug": ASTRA, "context_window": 200000,
         "supported_reasoning_levels": [{"effort": value} for value in levels]},
        {"slug": "other", "supported_reasoning_levels": [
            {"effort": "low"}, {"effort": "medium"}]},
        {"slug": "legacy"},
    ]}


class ChatGPTEfforts(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        env = patch.dict(os.environ, HAIKODE_CONFIG_DIR=root.name,
                         HAI_DISABLE_KEYSTORE="1")
        env.start()
        self.addCleanup(env.stop)
        self.root = root.name
        self.config = Config(os.path.join(root.name, "config.json"))
        for p in (patch.object(configtool, "Config", return_value=self.config),
                  patch.object(configtool, "access_token", return_value={"access": "fake"})):
            p.start()
            self.addCleanup(p.stop)
        fetch = patch.object(configtool.urllib.request, "urlopen")
        self.fetch = fetch.start()
        self.addCleanup(fetch.stop)
        self.respond(listing("low", "medium", "high", "xhigh", "max",
                             "ultra", "persistent"))

    def respond(self, body):
        response = self.fetch.return_value.__enter__.return_value
        response.read.return_value = json.dumps(body).encode()

    def bridge(self, command, *args):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(configtool.main([command, "chatgpt", *args]), 0)
        return output.getvalue().splitlines()

    def test_desktop_lists_supported_efforts_and_local_modes(self):
        self.assertIn(ASTRA, self.bridge("models"))
        self.assertEqual(self.bridge("efforts", ASTRA),
                         ["low", "medium", "high", "xhigh", "max", "ultra"])
        self.assertEqual(self.bridge("efforts", "other"), ["low", "medium"])
        self.assertEqual(self.bridge("efforts", "legacy"), ["low", "medium", "high"])
        self.fetch.assert_called_once()

    def test_live_provider_tracks_refresh_and_sends_max(self):
        client = build_provider(self.config, "chatgpt")
        self.assertNotIn("max", client.reasoning_efforts(ASTRA))
        self.fetch.assert_not_called()
        catalog = ModelCatalog(self.config)
        catalog.models("chatgpt", refresh=True)
        self.assertEqual(catalog.context_for("chatgpt", ASTRA), 200000)
        client.set_reasoning_effort("max", ASTRA)
        with self.assertRaisesRegex(ValueError, "long-running"):
            client.set_reasoning_effort("persistent", ASTRA)
        with patch.object(client, "_headers", return_value={}), \
                patch("haikode.providers.subscription.sse_json_events",
                      return_value=iter(())) as stream:
            list(client.stream([], [], ASTRA, 16))
        self.assertEqual(stream.call_args.args[1]["reasoning"]["effort"], "max")
        self.respond(listing("medium", "high"))
        catalog.models("chatgpt", refresh=True)
        self.assertEqual(client.reasoning_efforts(ASTRA), ("medium", "high"))
        with self.assertRaises(ValueError):
            client.set_reasoning_effort("max", ASTRA)

    def test_terminal_refresh_and_model_switch(self):
        self.config.data["providers"]["chatgpt"]["model"] = ASTRA
        repl = REPL(self.config, provider="chatgpt", cwd=self.root)
        self.addCleanup(repl.turn.close)
        self.assertIn(ASTRA, repl.handle_command("/models chatgpt"))
        self.assertIn("xhigh", repl.handle_command("/effort"))
        self.assertIn("live session", repl.handle_command("/effort max"))
        self.assertIn("parallel", repl.handle_command("/effort ultra"))
        self.assertEqual(repl.agent.reasoning_effort, "ultra")
        repl.handle_command("/model chatgpt/other")
        self.assertNotIn("max", repl.handle_command("/effort"))
        self.assertEqual(repl.agent.reasoning_effort, "")
        self.fetch.assert_called_once()

    def test_old_cache_refreshes_once_and_survives_network_failure(self):
        catalog = ModelCatalog(self.config)
        catalog.models("chatgpt")
        cache = catalog._cache_path
        old = json.loads(cache.read_text())
        del old["providers"]["chatgpt"]["efforts"]
        cache.write_text(json.dumps(old))
        ModelCatalog(self.config).models("chatgpt")
        self.assertEqual(self.fetch.call_count, 2)
        self.fetch.side_effect = OSError("offline")
        catalog.models("chatgpt", refresh=True)
        self.assertIn("chatgpt", catalog.errors)
        self.assertIn("max", self.bridge("efforts", ASTRA))

    def test_no_fixed_effort_omits_the_request_field(self):
        self.respond(listing("persistent"))
        self.bridge("models")
        self.assertEqual(self.bridge("efforts", ASTRA), [])
        client = build_provider(self.config, "chatgpt")
        with self.assertRaises(ValueError):
            client.set_reasoning_effort("medium", ASTRA)
        with patch.object(client, "_headers", return_value={}), \
                patch("haikode.providers.subscription.sse_json_events",
                      return_value=iter(())) as stream:
            list(client.stream([], [], ASTRA, 16))
        self.assertNotIn("effort", stream.call_args.args[1]["reasoning"])

    def test_bad_metadata_and_endpoint_changes(self):
        body = listing("high", "high", None, [], "max\nlow", "medium")
        body["models"][0]["supported_reasoning_levels"].extend([None, {}, 7])
        self.respond(body)
        self.bridge("models")
        self.assertEqual(self.bridge("efforts", ASTRA), ["high", "medium"])
        self.config.data["providers"]["chatgpt"]["base_url"] = "https://other.invalid"
        self.assertEqual(self.bridge("efforts", ASTRA), ["low", "medium", "high"])
        self.fetch.assert_called_once()
