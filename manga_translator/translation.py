"""Manage the local Bergamot process and its line-delimited JSON interface."""

import json
import queue
import re
import subprocess
import threading
from contextlib import AbstractContextManager
from html import escape, unescape

MAX_REQUEST_CHARS = 6000


def sentence_case(language, text):
    if language != "en" or not text.isupper() or len(re.findall(r"[A-Z]{2,}", text)) < 3:
        return text
    lower = re.sub(r"\bi\b", "I", text.lower())
    return re.sub(r"(^|[.!?]\s+)([^\w]*)([a-z])",
                  lambda match: match[1] + match[2] + match[3].upper(), lower)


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

    def translate(self, language: str, texts: list[str], emphasis=None) -> list[str]:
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
        html = emphasis is not None
        if emphasis is None:
            emphasis = [()] * len(texts)
        for text, words in zip(texts, emphasis, strict=True):
            text = sentence_case(language, text)
            if html:
                # HTML mode transfers the emphasis tags via Bergamot's word alignment.
                marked = {word.casefold() for word in words}
                text = re.sub(r"\S+", lambda m: f"<b>{escape(m[0], quote=False)}</b>"
                              if m[0].casefold() in marked else escape(m[0], quote=False), text)
            if len(text) > MAX_REQUEST_CHARS:
                raise ValueError("Ein OCR-Block ist für die lokale Übersetzung zu lang.")
            if size + len(text) > MAX_REQUEST_CHARS:
                translated.extend(self._request(language, batch, html))
                batch, size = [], 0
            batch.append(text)
            size += len(text)
        translated.extend(self._request(language, batch, html))
        if html:
            return [unescape(re.sub(r"<b>(.*?)</b>", lambda m: f"**{m[1]}**" if m[1].strip() else m[1],
                                    text, flags=re.DOTALL)) for text in translated]
        return translated

    def _request(self, language, texts, html):
        request = json.dumps({"language": language, "texts": texts, "html": html}, ensure_ascii=False)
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
