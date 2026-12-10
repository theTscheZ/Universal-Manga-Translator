"""Save a article text from an explicitly supplied MediaWiki page."""

import argparse
import json
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import URLError
from urllib.parse import parse_qs, unquote, urlencode, urlsplit
from urllib.request import Request, urlopen

from .context import read_entries


class _Article(HTMLParser):
    blocks = {"p", "h2", "h3", "h4", "h5", "h6", "li", "dt", "dd", "th", "td", "blockquote", "br"}
    hidden = {"sup", "script", "style"}

    def __init__(self):
        super().__init__()
        self.parts = []
        self.pending = []
        self.ignored = []

    def boundary(self):
        text = " ".join("".join(self.pending).split())
        if text:
            self.parts.append(text)
        self.pending.clear()

    def handle_starttag(self, tag, attrs):
        if tag in self.hidden:
            self.ignored.append(tag)
        elif not self.ignored and tag in self.blocks:
            self.boundary()

    def handle_endtag(self, tag):
        if self.ignored and self.ignored[-1] == tag:
            self.ignored.pop()
        elif not self.ignored and tag in self.blocks:
            self.boundary()

    def handle_data(self, data):
        if not self.ignored:
            self.pending.append(data)


def wiki_note(url, known_by, api=None):
    target = urlsplit(url)
    if target.scheme != "https" or not target.netloc or target.username or target.password:
        raise ValueError("Bitte einen öffentlichen HTTPS-Wiki-Link angeben.")
    host = target.hostname
    if not host or "." not in host:
        raise ValueError("Bitte den öffentlichen Domainnamen des Wikis angeben.")
    title = parse_qs(target.query).get("title", [None])[0]
    if title is None and "/wiki/" in target.path:
        title = unquote(target.path.split("/wiki/", 1)[1])
    if not title:
        raise ValueError("Die Wiki-Adresse muss /wiki/Titel oder ?title=Titel enthalten.")
    origin = f"https://{target.netloc}"
    if api is None:
        api = origin + ("/api.php" if host.endswith(".fandom.com") else "/w/api.php")
    endpoint = urlsplit(api)
    if endpoint.scheme != "https" or endpoint.netloc != target.netloc or endpoint.query or endpoint.fragment:
        raise ValueError("--api muss ein HTTPS-Endpunkt desselben Wikis sein.")
    parameters = urlencode({"action": "parse", "page": title, "prop": "text",
                            "redirects": 1, "disableeditsection": 1, "format": "json", "formatversion": 2})
    request = Request(f"{api}?{parameters}", headers={"User-Agent": "UniversalMangaTranslator/0.2 (personal wiki context)"})
    try:
        with urlopen(request, timeout=20) as response:
            payload = response.read(2_000_001)
        if len(payload) > 2_000_000:
            raise ValueError("Wiki-Antwort zu groß.")
        data = json.loads(payload)
        html = data["parse"]["text"]
    except (URLError, KeyError, TypeError, OSError) as error:
        raise RuntimeError(f"MediaWiki-Quelle konnte nicht gelesen werden: {error}") from error
    parser = _Article()
    parser.feed(html)
    parser.boundary()
    article = "\n".join(parser.parts)
    if not article:
        raise ValueError("Die Wiki-Seite enthielt keinen extrahierbaren Text.")
    return {"source": url, "known_by": known_by, "text": article}


def wiki_command(argv):
    parser = argparse.ArgumentParser(prog="manga_translator wiki")
    parser.add_argument("url", help="Öffentliche MediaWiki-Artikelseite")
    parser.add_argument("--api", help="Abweichende MediaWiki-API auf derselben Domain")
    parser.add_argument("--known-by", type=int, required=True, help="Frühestes spoilerfreies Kapitel")
    parser.add_argument("-o", "--output", required=True, type=Path, help="Kontext-JSON-Datei")
    parser.add_argument("--append", action="store_true", help="Quelle an vorhandene Kontextdatei anhängen")
    args = parser.parse_args(argv)
    if args.known_by < 0:
        raise ValueError("--known-by muss mindestens 0 sein.")
    entries = []
    if args.output.exists():
        if not args.append:
            raise ValueError(f"Die Kontextdatei existiert bereits: {args.output}")
        entries = read_entries(args.output, ("text",), "Kontext")
    entries.append(wiki_note(args.url, args.known_by, args.api))
    if args.append:
        temporary = args.output.with_suffix(args.output.suffix + ".tmp")
        temporary.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(args.output)
    else:
        with args.output.open("x", encoding="utf-8") as file:
            json.dump(entries, file, ensure_ascii=False, indent=2)
            file.write("\n")
    print(f"Wiki-Kontext: {args.output}")
    return 0
