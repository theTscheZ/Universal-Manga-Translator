"""Exercise the Codex App Server protocol and its chapter integration."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from manga_translator import __main__, chatgpt
from manga_translator.context import ProviderUnavailable
from scripts.make_demo import make_page


SERVER = """
import json
import sys

mode = sys.argv[1]
logged_in = mode != 'login'
turns = 0
for line in sys.stdin:
    call = json.loads(line)
    method = call.get('method')
    params = call.get('params', {})
    if 'id' not in call:
        continue
    events = []
    if method == 'initialize':
        result = {}
    elif method == 'config/read':
        result = {'config': {'model_provider': 'openai', 'forced_login_method': 'chatgpt'}}
        if mode in ('mcp', 'mcp-disabled'):
            result['config']['mcp_servers'] = {'existing-tool': {'enabled': mode == 'mcp'}}
    elif method == 'account/read':
        result = {'account': {'type': 'chatgpt'} if logged_in else None}
    elif method == 'account/login/start':
        assert params == {'type': 'chatgpt'}
        result = {'type': 'chatgpt', 'authUrl': 'https://auth.openai.com/test', 'loginId': 'login'}
        events = [{'method': 'account/login/completed', 'params': {'loginId': 'login', 'success': True}}]
        logged_in = True
    elif method == 'model/list':
        result = {'data': [{'displayName': 'GPT-6-Luna', 'model': 'gpt-6-luna',
                            'supportedReasoningEfforts': [{'reasoningEffort': 'low'}]}]}
    elif method == 'thread/start':
        assert params['ephemeral'] and params['approvalPolicy'] == 'never'
        result = {'thread': {'id': 'thread'}, 'model': params['model'], 'modelProvider': 'openai'}
    elif method == 'account/rateLimits/read':
        result = {'ordinaryUsageAllowed': True, 'rateLimits': {'primary': {'usedPercent': 4},
                  'credits': {'hasCredits': mode == 'paid', 'unlimited': False}}}
    elif method == 'turn/start':
        assert mode != 'paid'
        turns += 1
        assert mode != 'chapter' or turns == 1, 'A short page should use one model turn'
        assert params['model'] == 'gpt-6-luna' and params['effort'] == 'low'
        assert params['serviceTier'] == 'default'
        assert params['outputSchema']['additionalProperties'] is False
        payload = json.loads(params['input'][0]['text'])
        if payload.get('stage') == 'transcript':
            entries = payload['bubble_layout']
            output = {'bubbles': [{'index': entry['index'], 'source': entry['text'],
                                   'continues_previous': False, 'uncertain': False, 'german': 'Wir warten noch.'}
                                  for entry in entries if entry['index'] in payload['translate_indices']]}
        else:
            assert payload['dialogue_transcript']
            output = {'translations': ['Wir warten noch.' for item in payload['input']]}
        item = {'type': 'agentMessage', 'text': json.dumps(output), 'phase': 'finalAnswer'}
        result = {'turn': {'id': 'turn'}}
        events = [{'method': 'item/completed', 'params': {'threadId': 'thread', 'turnId': 'turn', 'item': item}},
                  {'method': 'turn/completed', 'params': {'threadId': 'thread',
                   'turn': {'id': 'turn', 'status': 'completed', 'items': []}}}]
    else:
        raise AssertionError(method)
    print(json.dumps({'id': call['id'], 'result': result}), flush=True)
    for event in events:
        print(json.dumps(event), flush=True)
"""


class CodexExecutableTests(unittest.TestCase):
    def test_windows_uses_winget_alias_outside_current_path(self):
        with tempfile.TemporaryDirectory() as directory:
            alias = Path(directory, "Microsoft", "WinGet", "Links", "codex.exe")
            with patch.object(chatgpt, "os") as system, patch.object(chatgpt.shutil, "which") as which:
                system.name = "nt"
                system.environ = {"LOCALAPPDATA": directory}
                which.side_effect = lambda name: name if name == str(alias) else None
                self.assertEqual(chatgpt._executable(), str(alias))

    def test_windows_reuses_npm_shim_already_on_path(self):
        with patch.object(chatgpt, "os") as system, patch.object(chatgpt.shutil, "which") as which:
            system.name = "nt"
            system.environ = {}
            which.side_effect = [None, "existing/codex.cmd"]
            self.assertEqual(chatgpt._executable(), "existing/codex.cmd")

    def test_missing_cli_explains_how_to_install_without_using_it(self):
        with patch.object(chatgpt.shutil, "which", return_value=None):
            with self.assertRaisesRegex(ProviderUnavailable, "setup.cmd"):
                chatgpt._executable()


class ChatGPTTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.server = self.directory / "server.py"
        self.server.write_text(SERVER, encoding="utf-8")

    def launch(self, mode):
        popen = subprocess.Popen

        def start(args, **kwargs):
            if args[1:2] == ["app-server"]:
                overridden = 'mcp_servers={"existing-tool"={command="manga-mcp-disabled",enabled=false}}' in args
                server_mode = "mcp-disabled" if mode == "mcp" and overridden else mode
                args = [sys.executable, "-u", str(self.server), server_mode]
            return popen(args, **kwargs)

        executable = patch.object(chatgpt, "_executable", return_value="codex")
        executable.start()
        self.addCleanup(executable.stop)
        return patch.object(chatgpt.subprocess, "Popen", side_effect=start)

    def test_browser_login_waits_for_the_official_callback(self):
        with self.launch("login"), patch.object(chatgpt.webbrowser, "open", return_value=True) as browser:
            chatgpt.sign_in()
        browser.assert_called_once_with("https://auth.openai.com/test")

    def test_existing_mcp_is_disabled_for_this_process(self):
        with self.launch("mcp"), chatgpt.AppServer() as server:
            self.assertEqual(server.account()["type"], "chatgpt")

    def test_extra_credits_abort_before_inference(self):
        with self.launch("paid"):
            with self.assertRaisesRegex(ProviderUnavailable, "Zusatzguthaben"):
                with chatgpt.ChatGPT(chatgpt.DEFAULT_MODEL):
                    self.fail("Der Übersetzer darf mit Zusatzguthaben nicht starten.")

    def test_short_chapter_uses_chatgpt_transcript_and_publishes_pdf(self):
        image, _ = make_page("en", None, 0)
        source = self.directory / "chapter.png"
        image.save(source)
        output = self.directory / "output"
        args = ["manga_translator", str(source), "-o", str(output), "--queue-file",
                str(self.directory / "queue.sqlite3"), "--source", "en", "--chatgpt"]
        with self.launch("chapter"), patch.object(sys, "argv", args):
            self.assertEqual(__main__.main(), 0)
        report = json.loads((output / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["engine"], "ChatGPT · GPT-6 Luna")
        self.assertEqual(report["totals"]["translated"], 2)
        self.assertEqual(len(report["pages"][0]["dialogue_transcript"]), 2)
        self.assertEqual((output / report["pdf"]).read_bytes()[:4], b"%PDF")
