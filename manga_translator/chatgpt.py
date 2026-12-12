"""ChatGPT subscription access through the official Codex App Server protocol."""

import json
import os
import queue
import re
import shutil
import subprocess
import threading
import webbrowser
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from urllib.parse import urlsplit

from .context import ContextualTranslator, ProviderUnavailable


DEFAULT_MODEL = "GPT-6 Luna"
LABEL = "ChatGPT"
EFFORT = "low"
TEST_SENTENCE = "The lantern is still burning."


def _windows_cli_candidates():
    for name in ("codex.exe", "codex.cmd"):
        yield name
    # The parent app may still have the PATH from before WinGet ran.
    for variable, parts in (
        ("LOCALAPPDATA", ("Microsoft", "WinGet", "Links", "codex.exe")),
        ("ProgramFiles", ("WinGet", "Links", "codex.exe")),
        ("APPDATA", ("npm", "codex.cmd")),
    ):
        if directory := os.environ.get(variable):
            yield str(Path(directory, *parts))


def _executable():
    candidates = _windows_cli_candidates() if os.name == "nt" else ("codex",)
    for candidate in candidates:
        if path := shutil.which(candidate):
            return path
    raise ProviderUnavailable("Codex fehlt. Führe unter Windows setup.cmd ohne -SkipCodex aus "
                              "oder installiere die offizielle Codex CLI und öffne die App erneut.")


def _error(method, error):
    if not isinstance(error, dict):
        error = {}
    kind = error.get("codexErrorInfo")
    if kind in ("usageLimitExceeded", "rateLimitExceeded", "sessionBudgetExceeded"):
        return ProviderUnavailable("Das enthaltene ChatGPT-/Codex-Kontingent ist erschöpft.")
    if kind == "unauthorized":
        return ProviderUnavailable("Die ChatGPT-Anmeldung ist abgelaufen. Melde dich erneut an.")
    if kind == "modelNotFound":
        return ProviderUnavailable("Das ausgewählte ChatGPT-Modell ist nicht verfügbar.")
    message = str(error.get("message", "")).strip()
    return ProviderUnavailable(f"Codex App Server · {method}: {message or 'keine gültige Antwort'}")


class CodexTimeout(ProviderUnavailable):
    """The CLI did not send the expected reply before the local deadline."""

    def __init__(self, phase, seconds):
        self.phase = phase
        self.seconds = seconds
        super().__init__(f"Codex-Zeitüberschreitung bei {phase} ({seconds:g} Sek. ohne passende Antwort).")


class AppServer:
    def __init__(self):
        self.process = None
        self.directory = None
        self.messages = queue.Queue()
        self.pending = []
        self.reader = None
        self.request_id = 0

    def __enter__(self):
        try:
            config = self._start()
            enabled = self._enabled_servers(config)
            if enabled:
                self.__exit__()
                config = self._start(enabled)
                if self._enabled_servers(config):
                    raise ProviderUnavailable("Codex erzwingt aktive MCP-Server. Der Übersetzungsmodus konnte sie nicht deaktivieren.")
            return self
        except BaseException:
            self.__exit__()
            raise

    @staticmethod
    def _enabled_servers(config):
        return [name for name, server in (config.get("mcp_servers") or {}).items() if server.get("enabled", True)]

    def _start(self, disabled=()):
        executable = _executable()
        self.messages = queue.Queue()
        self.pending.clear()
        env = {key: value for key, value in os.environ.items()
               if key.upper() not in {"OPENAI_API_KEY", "CODEX_API_KEY", "OPENAI_BASE_URL",
                                      "CODEX_CHATGPT_BASE_URL", "CHATGPT_BASE_URL"}}
        self.directory = TemporaryDirectory(prefix="manga-chatgpt-")
        # An override needs a valid transport even for a disabled server.
        disabled_config = ", ".join(
            f'{json.dumps(name, ensure_ascii=False)}={{command="manga-mcp-disabled",enabled=false}}'
            for name in disabled
        )
        try:
            self.process = subprocess.Popen(
                [executable, "app-server", "-c", 'forced_login_method="chatgpt"',
                 "-c", 'model_provider="openai"', "-c", 'web_search="disabled"',
                 "-c", "features.shell_tool=false", "-c", "features.apps=false",
                 "-c", "features.plugins=false",
                 *(("-c", f"mcp_servers={{{disabled_config}}}") if disabled else ())],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, encoding="utf-8", cwd=self.directory.name, env=env,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            self.reader = threading.Thread(target=self._read, daemon=True)
            self.reader.start()
            self.call("initialize", {"clientInfo": {"name": "universal-manga-translator",
                                                    "version": "0.1.0"}})
            self._send({"method": "initialized"})
            config = self.call("config/read", {"includeLayers": False}).get("config") or {}
            backend = config.get("chatgpt_base_url") or "https://chatgpt.com/backend-api/"
            provider = (config.get("model_providers") or {}).get("openai") or {}
            if (backend.rstrip("/") != "https://chatgpt.com/backend-api"
                    or config.get("openai_base_url") or provider.get("base_url")
                    or config.get("model_provider") != "openai"
                    or config.get("forced_login_method") != "chatgpt"):
                raise ProviderUnavailable("Die aktive Codex-Konfiguration bestätigt den offiziellen ChatGPT-Anbieter nicht.")
            return config
        except BaseException:
            self.__exit__()
            raise

    def __exit__(self, *_):
        try:
            if self.process:
                self.process.stdin.close()
                try:
                    self.process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait()
                if self.reader:
                    self.reader.join()
                self.process.stdout.close()
                self.process = None
        finally:
            if self.directory:
                self.directory.cleanup()

    def _read(self):
        try:
            for line in self.process.stdout:
                try:
                    message = json.loads(line)
                except ValueError:
                    continue
                if isinstance(message, dict):
                    self.messages.put(message)
        finally:
            self.messages.put(None)

    def _send(self, message):
        try:
            self.process.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
            self.process.stdin.flush()
        except OSError as error:
            raise ProviderUnavailable("Die Verbindung zum Codex App Server wurde beendet.") from error

    def _wait(self, matches, timeout, *, phase="einer Serveranfrage"):
        for index, message in enumerate(self.pending):
            if matches(message):
                return self.pending.pop(index)
        deadline = monotonic() + timeout
        while True:
            try:
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise queue.Empty
                message = self.messages.get(timeout=remaining)
            except queue.Empty as error:
                raise CodexTimeout(phase, timeout) from error
            if message is None:
                code = self.process.poll()
                suffix = f" (Exitcode {code})" if code is not None else ""
                raise ProviderUnavailable(f"Der Codex App Server wurde beendet{suffix}.")
            if "id" in message and "method" in message:
                self._send({"id": message["id"], "error": {"code": -32601, "message": "Unsupported request"}})
            elif matches(message):
                return message
            elif message.get("method") in ("account/login/completed", "turn/completed", "item/completed"):
                self.pending.append(message)

    def call(self, method, params=None, timeout=30):
        self.request_id += 1
        identifier = self.request_id
        self._send({"id": identifier, "method": method, "params": params or {}})
        reply = self._wait(lambda msg: msg.get("id") == identifier, timeout, phase=method)
        if "error" in reply:
            raise _error(method, reply["error"])
        result = reply.get("result")
        if not isinstance(result, dict):
            raise _error(method, None)
        return result

    def account(self):
        account = self.call("account/read", {"refreshToken": False}).get("account")
        if not isinstance(account, dict) or account.get("type") != "chatgpt":
            raise ProviderUnavailable("ChatGPT ist nicht angemeldet. Wähle in den Einstellungen „Mit ChatGPT anmelden“.")
        return account

    def login(self):
        try:
            return self.account()
        except ProviderUnavailable:
            pass
        result = self.call("account/login/start", {"type": "chatgpt"})
        url = urlsplit(result.get("authUrl", ""))
        login_id = result.get("loginId")
        if (result.get("type") != "chatgpt" or not login_id or url.scheme != "https"
                or url.hostname != "auth.openai.com" or url.username or url.password):
            raise ProviderUnavailable("Der Codex App Server lieferte keinen offiziellen ChatGPT-Anmeldelink.")
        if not webbrowser.open(url.geturl()):
            raise ProviderUnavailable("Der Browser konnte für die ChatGPT-Anmeldung nicht geöffnet werden.")
        completed = self._wait(lambda msg: msg.get("method") == "account/login/completed"
                               and (msg.get("params") or {}).get("loginId") == login_id, 300)["params"]
        if not completed.get("success"):
            raise _error("ChatGPT-Anmeldung", {"message": completed.get("error")})
        return self.account()

    def _models(self):
        cursor = None
        seen = set()
        while True:
            result = self.call("model/list", {"modelProvider": "openai", "cursor": cursor})
            for entry in result.get("data", []):
                if isinstance(entry, dict) and isinstance(entry.get("model"), str) and not entry.get("hidden"):
                    yield entry
            cursor = result.get("nextCursor")
            if not cursor or cursor in seen:
                return
            seen.add(cursor)

    @staticmethod
    def _supports_low(entry):
        return any(isinstance(option, dict) and option.get("reasoningEffort") == EFFORT
                   for option in entry.get("supportedReasoningEfforts", []))

    def model_options(self):
        options = {}
        for entry in self._models():
            if self._supports_low(entry):
                name = entry.get("displayName")
                options.setdefault(entry["model"], name if isinstance(name, str) and name.strip() else entry["model"])
        return tuple(sorted(options.items(), key=lambda item: (item[1].casefold(), item[0])))

    def model(self, requested):
        requested_key = re.sub(r"[\s-]+", "-", requested.casefold().strip())
        # Prefer an exact stable model ID over a potentially shared display alias.
        alias = None
        for entry in self._models():
            names = {re.sub(r"[\s-]+", "-", entry[field].casefold().strip())
                     for field in ("id", "model", "displayName") if isinstance(entry.get(field), str)}
            if requested_key == entry["model"].casefold():
                return self._compatible_model(entry, requested)
            if requested_key in names and alias is None:
                alias = entry
        if alias is not None:
            return self._compatible_model(alias, requested)
        raise ProviderUnavailable(f"{requested} ist in diesem ChatGPT-Konto nicht verfügbar.")

    def _compatible_model(self, entry, requested):
        if not self._supports_low(entry):
            raise ProviderUnavailable(f"{requested} bietet in diesem Konto keine Denkstufe „Gering“ an.")
        return entry["model"]

    def included_quota(self, model):
        current = self.call("account/rateLimits/read")
        limits = current.get("rateLimits") or {}
        specific = [item for key, item in (current.get("rateLimitsByLimitId") or {}).items()
                    if key == model or item.get("normalModelSlug") == model]
        for item in [limits, *specific]:
            credits = item.get("credits") or {}
            if credits.get("hasCredits") is True or credits.get("unlimited") is True or item.get("individualLimit"):
                raise ProviderUnavailable("ChatGPT meldet Zusatzguthaben oder ein Ausgabenlimit. "
                                          "Die App startet nur mit prüfbarem, enthaltenem Kontingent.")
            windows = [window for key in ("primary", "secondary") if (window := item.get(key)) is not None]
            if (item.get("rateLimitReachedType") or item.get("spendControlReached") is True
                    or any(window.get("usedPercent", 100) >= 100 for window in windows)):
                raise ProviderUnavailable("Das enthaltene ChatGPT-/Codex-Kontingent ist erschöpft.")
        credits = limits.get("credits") or {}
        if current.get("ordinaryUsageAllowed") is False:
            raise ProviderUnavailable("Das Konto erlaubt derzeit keine reguläre Nutzung des enthaltenen Kontingents.")
        if (current.get("ordinaryUsageAllowed") is not True
                or not (limits.get("primary") or limits.get("secondary"))
                or credits.get("hasCredits") is not False or credits.get("unlimited") is not False):
            raise ProviderUnavailable("Das enthaltene Kontingent ließ sich ohne mögliche Zusatzkosten nicht bestätigen.")

    def respond(self, model, schema, instruction, payload):
        started = self.call("thread/start", {
            "ephemeral": True, "cwd": self.directory.name, "model": model, "modelProvider": "openai",
            "sandbox": "read-only", "approvalPolicy": "never",
            "serviceTier": "default",
            "baseInstructions": instruction + " Antworte direkt mit JSON und benutze keine Werkzeuge.",
        })
        if started.get("model") != model or started.get("modelProvider") != "openai":
            raise ProviderUnavailable("Codex hat das ausgewählte Modell oder den Anbieter nicht bestätigt.")
        thread_id = (started.get("thread") or {}).get("id")
        if not thread_id:
            raise _error("thread/start", None)
        self.account()
        self.included_quota(model)
        sent = self.call("turn/start", {
            "threadId": thread_id, "model": model, "effort": EFFORT, "outputSchema": schema,
            "serviceTier": "default",
            "approvalPolicy": "never", "sandboxPolicy": {"type": "readOnly", "networkAccess": False},
            "input": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
        })
        turn_id = (sent.get("turn") or {}).get("id")
        if not turn_id:
            raise _error("turn/start", None)
        completed = self._wait(lambda msg: msg.get("method") == "turn/completed"
                               and (msg.get("params") or {}).get("threadId") == thread_id
                               and msg["params"].get("turn", {}).get("id") == turn_id, 240, phase="der Übersetzungsantwort")["params"]["turn"]
        items = [msg["params"]["item"] for msg in self.pending
                 if msg.get("method") == "item/completed" and msg["params"].get("turnId") == turn_id]
        self.pending = [msg for msg in self.pending if (msg.get("params") or {}).get("turnId") != turn_id]
        if completed.get("status") != "completed":
            raise _error("Übersetzung", completed.get("error"))
        for item in reversed(items or completed.get("items", [])):
            if item.get("type") == "agentMessage" and item.get("text") and item.get("phase") != "commentary":
                try:
                    return json.loads(item["text"])
                except ValueError as error:
                    raise RuntimeError("ChatGPT lieferte keine gültige strukturierte Antwort.") from error
        raise RuntimeError("ChatGPT lieferte keinen übersetzbaren Inhalt.")


class ChatGPT(ContextualTranslator):
    def __init__(self, model):
        self.requested = model
        self.server = AppServer()

    def __enter__(self):
        self.server.__enter__()
        try:
            self.server.account()
            self.model = self.server.model(self.requested)
            self.server.included_quota(self.model)
            return self
        except BaseException:
            self.server.__exit__()
            raise

    def __exit__(self, *exc):
        self.server.__exit__(*exc)

    def _chat(self, schema, instruction, payload, field):
        response = self.server.respond(self.model, schema, instruction, payload)
        if not isinstance(response, dict) or field not in response:
            raise RuntimeError(f"ChatGPT lieferte kein gültiges Ergebnis für {field}.")
        return response[field]


def sign_in():
    with AppServer() as server:
        server.login()


def model_options():
    """Query the signed-in catalog without inference or quota consumption."""
    with AppServer() as server:
        server.account()
        return server.model_options()


def test_model(model):
    with ChatGPT(model) as engine:
        return engine.translate("en", [TEST_SENTENCE], {})[0]
