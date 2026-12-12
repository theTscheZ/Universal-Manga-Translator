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
from manga_translator.desktop_service import DesktopService
from manga_translator.jobs import Queue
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
        assert mode not in ('chapter', 'batch') or turns == 1, 'Expected one model turn'
        assert params['model'] == 'gpt-6-luna' and params['effort'] == 'low'
        assert params['serviceTier'] == 'default'
        assert params['outputSchema']['additionalProperties'] is False
        payload = json.loads(params['input'][0]['text'])
        if 'pages' in payload:
            assert mode == 'batch'
            assert [page['page'] for page in payload['pages']] == [1, 2, 3]
            shape = params['outputSchema']['properties']['bubbles']
            ids = [row['response_id'] for p in payload['pages'] for row in p['bubble_layout']]
            assert shape['type'] == 'object' and shape['required'] == ids and shape['additionalProperties'] is False
            german = {1: 'Wir warten noch.', 2: 'Wir hoffen noch.', 3: 'Wir bleiben hier.'}
            output = {'bubbles': {entry['response_id']: {'source': '', 'continues_previous': False,
                                  'uncertain': False, 'german': german[page['page']]}
                                  for page in reversed(payload['pages']) for entry in reversed(page['bubble_layout'])}}
        elif payload.get('stage') == 'transcript':
            assert mode != 'batch'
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

    def test_timeout_identifies_the_stalled_rpc_without_retrying(self):
        server = chatgpt.AppServer()
        with patch.object(server, "_send") as send:
            with self.assertRaisesRegex(chatgpt.CodexTimeout, "account/rateLimits/read"):
                server.call("account/rateLimits/read", timeout=0.01)
        send.assert_called_once()

    def test_translation_timeout_stops_before_the_next_job_and_preserves_drafts(self):
        from manga_translator import formats
        from manga_translator.staged_chapter import original_location

        image, _ = make_page("en", None, 0)
        source = self.directory / "chapter"
        source.mkdir()
        image.save(source / "1.png")
        image.save(source / "2.png")
        service = DesktopService(self.directory / "queue.sqlite3")
        service.save({**service.settings(), "library": str(self.directory / "library"), "model": chatgpt.LABEL})
        job = service.add_local(source, "First test", "en", False)
        later = service.add_local(source, "Later test", "en", False)
        draft = {"translations": ["Vorhanden."], "learned": []}
        with Queue(service.queue) as queue:
            row = queue.get(job)
            actual_source = original_location(row, json.loads(row["settings"]))
            queue.prepare(job, formats.fingerprint(actual_source), ["1.png", "2.png"])
            queue.store_analysis(job, 1, {"regions": []})
            queue.store_draft(job, 1, draft)
            queue.move(job, "running", ("queued",))
            queue.advance_stage(job, "auto", "translate", False)
        with patch("manga_translator.staged_chapter._translate",
                   side_effect=chatgpt.CodexTimeout("der Übersetzungsantwort", 240)) as translate:
            self.assertEqual(__main__._queue_command(["--queue-file", str(service.queue), "run"]), 1)
        translate.assert_called_once()
        with Queue(service.queue) as queue:
            self.assertTrue(queue.queue_paused())
            self.assertIn("Übersetzungsantwort", queue.queue_pause_reason())
            self.assertEqual(queue.get(job)["status"], "queued")
            self.assertEqual(queue.get(later)["status"], "queued")
            self.assertEqual(queue.drafts(job), {1: draft})
            self.assertIsNotNone(queue.pages(job)[0]["analysis"])
            self.assertEqual(queue.workflow(job)["stage"], "translate")
            queue.set_queue_paused(False)
            self.assertEqual(queue.next()["id"], job)

    def test_timeout_after_explicit_cancel_does_not_pause_other_chapters(self):
        service = DesktopService(self.directory / "queue.sqlite3")
        from manga_translator.jobs import job_settings
        with Queue(service.queue) as queue:
            job = queue.add("chapter.cbz", self.directory / "out", job_settings())
            queue.move(job, "running", ("queued",))
            queue.move(job, "cancelled", ("running",))
            self.assertFalse(queue.set_queue_paused(True, interrupted=(job, "Zeitüberschreitung")))
            self.assertFalse(queue.queue_paused())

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

    def test_desktop_chapter_batches_three_pages_and_typesets_each_correctly(self):
        image, _ = make_page("en", None, 0)
        source = self.directory / "chapter"
        source.mkdir()
        for number in (1, 2, 3):
            image.save(source / f"{number}.png")
        service = DesktopService(self.directory / "queue.sqlite3")
        service.save({**service.settings(), "library": str(self.directory / "library"), "model": chatgpt.LABEL})
        job = service.add_local(source, "Batch test", "en", False)
        with self.launch("batch"), Queue(service.queue) as queue:
            __main__._run(queue, queue.get(job))
            output = Path(queue.get(job)["output"])
            self.assertEqual(queue.draft_numbers(job), {1, 2, 3})
        report = json.loads((output / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["totals"]["translated"], 6)
        for record, german in zip(report["pages"], ("Wir warten noch.", "Wir hoffen noch.", "Wir bleiben hier."),
                                  strict=True):
            self.assertEqual([r["german"] for r in record["regions"] if r["status"] == "übersetzt"],
                             [german, german])
