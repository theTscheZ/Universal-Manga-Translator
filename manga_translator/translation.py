"""Manage the local Bergamot process and its line-delimited JSON interface."""

import json
import queue
import subprocess
import threading
from contextlib import AbstractContextManager

MAX_REQUEST_CHARS = 6000


class Bergamot(AbstractContextManager):
    def __init__(self, executable, script):
        self.executable = executable
        self.script = script
        self.process = None
        self.replies = queue.Queue()

    @staticmethod
    def _read_replies(process, replies):
        for line in process.stdout:
            replies.put(line)
        replies.put(None)

    def translate(self, language: str, texts: list[str]) -> list[str]:
        if not texts:
            return []
        if not self.process:
            self.process = subprocess.Popen(
                [self.executable, str(self.script)], text=True, encoding="utf-8",
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            )
            self.replies = queue.Queue()
            threading.Thread(target=self._read_replies, args=(self.process, self.replies), daemon=True).start()

        translated = []
        batch = []
        size = 0
        for text in texts:
            if len(text) > MAX_REQUEST_CHARS:
                raise ValueError("Ein OCR-Block ist für die lokale Übersetzung zu lang.")
            if size + len(text) > MAX_REQUEST_CHARS:
                translated.extend(self._request(language, batch))
                batch, size = [], 0
            batch.append(text)
            size += len(text)
        return translated + self._request(language, batch)

    def _request(self, language, texts):
        request = json.dumps({"language": language, "texts": texts}, ensure_ascii=False)
        try:
            self.process.stdin.write(request + "\n")
            self.process.stdin.flush()
            line = self.replies.get(timeout=90)
        except (BrokenPipeError, queue.Empty) as error:
            raise RuntimeError("Die lokale Übersetzungsengine antwortet nicht.") from error
        if line is None:
            raise RuntimeError("Die lokale Übersetzungsengine wurde vorzeitig beendet.")
        result = json.loads(line)
        if not isinstance(result, list) or len(result) != len(texts) or not all(isinstance(item, str) for item in result):
            raise RuntimeError("Die lokale Übersetzungsengine lieferte eine ungültige Antwort.")
        return result

    def __exit__(self, *exc):
        self.reset()

    def reset(self):
        if self.process:
            try:
                self.process.stdin.close()
            except BrokenPipeError:
                pass
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
            finally:
                self.process.stdout.close()
                self.process = None
