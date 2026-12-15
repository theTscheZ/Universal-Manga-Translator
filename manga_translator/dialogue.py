"""Use chapter-safe dialogue style notes for short English conversations."""

import re
from difflib import SequenceMatcher


_STYLE = re.compile(r"(?i)\b(?:anrede|duzen|duzt|duze|siezen|siezt|sieze|du-form|sie-form|umgangssprache|umgangssprachlich|"
                    r"gesprochenes deutsch|dialogstil|sprachstil)\b|[„«\"]du[“»\"]")
_INFORMAL = re.compile(r"(?i)\b(?:duzen|duzt|du-form|duze)\b|[„«\"]du[“»\"]|anrede\s*[:=]\s*du\b")
_CONFLICT = re.compile(r"(?i)\b(?:siezen|siezt|sie-form|sieze|kein du|anrede\s*[:=]\s*sie)\b"
                       r"|\b(?:nicht|nie|niemals|kein)\b[^.!?\n]{0,32}\bdu(?:zen|zt|ze)?\b")
_FORMAL = re.compile(r"\b(?:Sie|Ihnen|Ihr(?:e[nrms]?)?)\b")
_PROTECTED = re.compile(
    r"(?i)\b(?:sir|madam|ma'am|mr|mrs|miss|ms|professor|doctor|master|majesty|lord|teacher|"
    r"please|excuse me|pardon|everyone|everybody|gentlemen|ladies|you (?:two|all|both|guys|people))\b")
_CUES = (("Hey buddy, ", r"Hey,? (?:Kumpel|Freund), "), ("Dude, ", r"Alter, "))


def style_note(item, passage):
    return not item.get("source") and bool(_STYLE.search(passage))


def prefers_informal(settings):
    chapter = settings.get("chapter")
    if chapter is None:
        return False
    notes = "\n".join(item["text"] for item in settings.get("context", ())
                      if item["known_by"] <= chapter and style_note(item, item["text"]))
    return bool(_INFORMAL.search(notes) and not _CONFLICT.search(notes))


def _consistent(base, candidate):
    if not candidate or _FORMAL.search(candidate) or re.search(r"\b(?:Kumpel|Alter|Buddy|Hey)\b", candidate):
        return False
    if re.findall(r"\d+", base) != re.findall(r"\d+", candidate):
        return False
    negatives = r"(?i)\b(?:nicht|nie|nichts|kein\w*|niemand\w*)\b"
    if len(re.findall(negatives, base)) != len(re.findall(negatives, candidate)):
        return False
    # Keep names, nouns and the original question/exclamation. In particular
    # a model must not turn a command into a new sentence about the cue.
    nouns = set(re.findall(r"(?<=\s)[A-ZÄÖÜ][a-zäöüß]{3,}\b", _FORMAL.sub("", base)))
    return (all(noun in candidate for noun in nouns)
            and SequenceMatcher(None, base.lower(), candidate.lower(), autojunk=False).ratio() >= .57)


def _informal(engine, english, base):
    """Re-decode a whole clause with a familiar addressee, never splice pronouns."""
    addressed = re.search(r"(?i)\byou(?:r(?:s|self)?)?\b|^(?:don't|do not)\b", english)
    if (not _FORMAL.search(base) or _PROTECTED.search(english)
            or not (addressed or re.match(r"^\w+en Sie\b", base))):
        return base
    prompts = [prefix + english[0].lower() + english[1:] for prefix, _ in _CUES]
    choices = []
    for (_, prefix), result in zip(_CUES, engine.translate("en", prompts), strict=True):
        match = re.match(prefix, result)
        if not match:
            continue
        candidate = result[match.end():].strip()
        if not _consistent(base, candidate):
            continue
        candidate = candidate[0].upper() + candidate[1:]
        punctuation = re.search(r"[.!?…]+$", english)
        if punctuation:
            candidate = candidate.rstrip("!?….") + punctuation[0]
        choices.append(candidate)
    if not choices:
        return base
    # Prefer the reading retaining the most individual source details.
    return max(choices, key=lambda s: len(set(base.lower().split()) & set(s.lower().split())))


def refine(engine, source, german, nearby):
    """Retry formal speech only when there is evidence of familiar address."""
    if (not source or not german or len(source) > 400 or not _FORMAL.search(german)
            or _PROTECTED.search(source) or "**" in german):
        return german
    if not (re.search(r"(?i)\b(?:don't|shut up|dude|idiot)\b", source)
            or any(re.search(r"(?i)\b(?:du|dir|dich|dein\w*)\b", t) for t in nearby)):
        return german
    parts = re.split(r"(?<=[!?.])\s+(?=[a-zA-Z])", source)
    if len(parts) > 5:
        return german
    texts = [re.sub(r"\bi\b", "I", p.capitalize()) if p.isupper() else p for p in parts]
    bases = [german] if len(parts) == 1 else engine.translate("en", texts)
    if not all(bases):
        return german
    result = [_informal(engine, text, base) for text, base in zip(texts, bases, strict=True)]
    return " ".join(result) if result != bases else german
