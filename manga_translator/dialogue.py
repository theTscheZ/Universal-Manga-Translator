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
_ECHO = re.compile(r"(?i)^don['’]t (ack|ah|eh|huh|hmm+|oh|oops|ouch|ugh|wow|yeah) me[!?]+$")
_IDIOMS = (
    (r"^hold up(?=[,!?])", "Wait a second"),
    (r"\bfinish (?=(?:your|the) (?:tea|coffee|milk|juice|beer|drink|water)\b)", "drink up "),
    (r"\b(i'm|i am) going on a date\b", "I have a date"),
    (r"\bdoofus\b", "idiot"),
    (r"\bfor all I care(?=[!.?]*$)", "if you want"),
    (r"^what to do now(?=[.!?]*$)", "What should I do now"),
    (r"\b(can't|cannot) get (it|this|that) off me(?=[.!?]*$)", r"\1 shake \2 off"),
)


def style_note(item, passage):
    return not item.get("source") and bool(_STYLE.search(passage))


def preferences(settings):
    chapter = settings.get("chapter")
    if chapter is None:
        return False, False
    notes = "\n".join(item["text"] for item in settings.get("context", ())
                      if item["known_by"] <= chapter and style_note(item, item["text"]))
    casual = re.search(r"(?i)\b(?:gesprochenes deutsch|umgangssprache|umgangssprachlich)\b", notes)
    informal = _INFORMAL.search(notes) and not _CONFLICT.search(notes)
    return bool(informal), bool(casual)


def _spoken(text):
    """Disambiguate idioms in the English model input, leaving OCR untouched."""
    for pattern, substitute in _IDIOMS:
        text = re.sub(pattern, substitute, text, flags=re.I)
    return text[0].upper() + text[1:]


def predicate(start, end, casual):
    """Distinguish a personal attachment from fastening a physical object."""
    clause = start.capitalize() + " " + end.lower()
    if casual and re.fullmatch(r"attached to (?:me|you|us|him|her|them)[.!?…]*", end, re.I):
        clause = re.sub(r"^(He|She) got ", r"\1's ", clause)
    return clause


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


def refine(engine, source, german, preferences, nearby, preceding, terms):
    informal, casual = preferences
    if (not (informal or casual) or not source or not german or len(source) > 400
            or _PROTECTED.search(source) or "**" in german):
        return german
    # Do not let a student's style override a formal conversation elsewhere.
    peer = informal and (re.search(r"(?i)\b(?:don't|shut up|dude|idiot|doofus)\b", source)
                         or any(re.search(r"(?i)\b(?:du|dir|dich|dein\w*)\b", t) for t in nearby))
    parts = re.split(r"(?<=[!?\.])\s+(?=[a-zA-Z])", source)
    if len(parts) > 5:
        return german
    sentences = []
    for part in parts:
        text = part.capitalize() if part.isupper() else part
        text = re.sub(r"\bi\b", "I", text)
        spoken = _spoken(text) if casual else text
        if terms and any(t.casefold() in text.casefold() and t.casefold() not in spoken.casefold() for t in terms):
            return german
        sentences.append(spoken)
    changed = any(a.casefold() != b.casefold() for a, b in zip(parts, sentences))
    if not changed and not (peer and (_FORMAL.search(german) or any(map(_ECHO.fullmatch, parts)))):
        return german
    if len(parts) == 1 and sentences[0].casefold() == source.casefold():
        baselines = [german]
    else:
        baselines = engine.translate("en", sentences)
    output = []
    for text, baseline in zip(sentences, baselines, strict=True):
        if not baseline:
            return german
        # "Don't 'huh' me!" quotes the other speaker, not a verb. Require
        # a matching interjection nearby before treating it as such.
        echo = _ECHO.fullmatch(text)
        if echo and peer and not terms and any(
                re.search(r"\b" + echo[1] + r"[!?]", previous, re.I) for previous in preceding):
            output.append(f"Spar dir dein „{echo[1].capitalize()}“!")
            continue
        if (len(text.split()) == 1 and len(baseline.split()) == 2
                and baseline.split()[0] == baseline.split()[1] and baseline.endswith("?")):
            baseline = baseline.split()[0]
        output.append(_informal(engine, text, baseline) if peer else baseline)
    return " ".join(output)
