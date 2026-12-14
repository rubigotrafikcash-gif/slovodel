"""Карта текста для живого чтения. Только написание и проверяемые позиции."""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterator

from . import __version__
from .metrics import ABBREV, FINAL_ABBREV, VOWELS, cleaned, russian_token, script_hygiene, words

METHOD_VERSION = "0.14.0"
DEFAULT_BREATH_VOWELS = 24
MAX_GROUPS = 1024
MAX_POSITIONS = 64  # per kind and group, also per kind and line of verse
_ACUTE = "\u0301"

# Editorial prompts only. No pronunciation dictionary or chosen readings.
_HOMOGRAPHS = frozenset("""
    замок замка замку замком замки замков замках замке
    мука муки муку мукой муке атлас атласа атласы ирис ирисы
    орган органа органы кружки стрелки белки полки плачу паром
    дороги стороны реки воротах стоит стоят уже потом жаркое
    проволочка хлопок хлопка пропасть вести соли село
    все узнаете осел передохнем узнаем перепел берег
""".split())
_NUMERALS = frozenset("""
    ноль нуля один одна одно одни одного одной два две двух двум двумя
    три трёх трех трём трем тремя четыре четырёх четырех пять шесть семь восемь девять десять
    пяти шести семи восьми девяти десяти одиннадцать двенадцать тринадцать
    четырнадцать пятнадцать шестнадцать семнадцать восемнадцать девятнадцать
    двадцать тридцать сорок пятьдесят шестьдесят семьдесят восемьдесят
    девяносто сто двести триста четыреста пятьсот шестьсот семьсот
    восемьсот девятьсот тысяча тысячи тысяч миллион миллиона миллионов
    миллиард полтора полторы
""".split())
# Collapse digit groups before splitting. A time, fraction, decimal, date, range
# or number with thousands separators should not manufacture speech pauses.
_NUMBER = re.compile(
    r"\d+(?:(?:[.,:/]|[ \t]*[-–—][ \t]*|[ \u00a0\u202f](?=\d{3}(?!\d)))\d+)*"
)
_BREAK = re.compile(
    r"""(?:[.!?…/,;:–—]|(?<!\S)-(?=\s|$))(?:[ \t»”"')\]]*[.!?…/,;:–—])*"""
)
_CAPITAL = re.compile(r"\s+[А-ЯЁA-Z]")
_INITIALS = re.compile(r"(?<!\w)(?:(?:[А-ЯЁ]\.[ \t]*){2,3}|[А-ЮЁ]\.[ \t]*)(?=[А-ЯЁ][а-яё])")
_TAIL = re.compile(r"[бвгджзйклмнпрстфхцчшщ]+$")
_HEAD = re.compile(r"[бвгджзйклмнпрстфхцчшщ]+")


def _abbreviation(match: re.Match) -> str:
    token = match.group()
    masked = token.replace(".", " ")
    if token.casefold() in FINAL_ABBREV and _CAPITAL.match(match.string, match.end()):
        return masked[:-1] + "."
    return masked


def _segments(line: str) -> Iterator[tuple[str, str]]:
    line = _NUMBER.sub("0", line)
    line = ABBREV.sub(_abbreviation, line)
    line = _INITIALS.sub(lambda m: m.group().replace(".", " "), line)
    start = 0
    for boundary in _BREAK.finditer(line):
        marks = boundary.group()
        end = "manual" if "/" in marks else (
            "sentence" if any(c in marks for c in ".!?…") else "punctuation"
        )
        yield line[start:boundary.start()], end
        start = boundary.end()
    yield line[start:], "line"


def _tokens(segment: str) -> Iterator[str]:
    for match in re.finditer(r"0|[^0]+", segment):
        if match.group() == "0":
            yield "0"
        else:
            yield from words(match.group())


def _junction(left: str, right: str) -> bool:
    """Same adjacent consonant letter, or four consonant letters at a join."""
    if not left or not right:
        return False
    tail, head = _TAIL.search(left[-4:]), _HEAD.match(right[:4])
    return bool(tail and head and (
        left[-1] == right[0] or len(tail.group()) + len(head.group()) >= 4
    ))


def _cue(record: dict, key: str, position: int | list[int]) -> None:
    items = record.setdefault(key, [])
    if len(items) < MAX_POSITIONS:
        items.append(position)
    else:
        record["positions_limited"] = True


def _group(segment: str, frequencies: Counter, verse_line: dict | None,
           threshold: int) -> tuple[dict, str, str]:
    record = {"tokens": 0, "words": 0, "russian_words": 0, "vowels": 0}
    first = previous = ""
    last_seen: dict[str, int] = {}
    for i, token in enumerate(_tokens(segment), 1):
        record["tokens"] = i
        if token == "0":
            _cue(record, "digits", i)
            previous = ""
            continue
        record["words"] += 1
        if not russian_token(token):
            _cue(record, "other_script", i)
            previous = ""
            continue
        form = token.replace(_ACUTE, "")
        frequencies[form] += 1
        record["russian_words"] += 1
        if i == 1:
            first = form
        if form in last_seen and i - last_seen[form] <= 3:
            _cue(record, "near_repeat", [last_seen[form], i])
        last_seen[form] = i
        if _junction(previous, form):
            _cue(record, "junction", [i - 1, i])
        previous = form

        vowel = marks = yo = 0
        for offset, char in enumerate(token):
            if char in VOWELS:
                vowel += 1
                record["vowels"] += 1
                if verse_line is not None:
                    verse_line["vowels"] += 1
            if char == "ё":
                yo += 1
                kind = "yo"
            elif char == _ACUTE and offset and token[offset - 1] in VOWELS:
                marks += 1
                kind = "acute"
            else:
                continue
            _cue(record, kind, [i, vowel])
            if verse_line is not None:
                _cue(verse_line, kind, verse_line["vowels"])
        if marks != token.count(_ACUTE) or marks > 1 or (marks and yo and "ё" + _ACUTE not in token):
            _cue(record, "check_marks", i)
        if form in _HOMOGRAPHS and not (marks or yo):
            _cue(record, "homographs", i)
        if form in _NUMERALS:
            _cue(record, "numerals", i)
    record["breath_review"] = record["vowels"] > threshold
    return record, first, previous


def _scan(text: str, verse: bool, threshold: int) -> tuple[dict, Counter]:
    if type(threshold) is not int or threshold < 1:
        raise ValueError("INVALID_BREATH_THRESHOLD")
    prepared, _, _, _ = script_hygiene(unicodedata.normalize("NFC", text))
    safe = cleaned(prepared)
    frequencies: Counter = Counter()
    groups, lines = [], []
    total = dict(groups=0, lines=0, words=0, russian_words=0, vowels=0, breath_review=0)
    stanza = 0
    new_stanza = True
    prev_start = prev_end = ""
    prev_line_start = prev_line_end = ""
    for line_no, line in enumerate(safe.splitlines(), 1):
        if not line.strip():
            new_stanza = True
            prev_start = prev_end = ""
            prev_line_start = prev_line_end = ""
            continue
        verse_line = {"line": line_no, "vowels": 0} if verse else None
        number = 0
        for segment, end in _segments(line):
            group, first, last = _group(segment, frequencies, verse_line, threshold)
            if not group["tokens"]:
                continue
            if new_stanza:
                stanza += 1
                new_stanza = False
            number += 1
            group.update(line=line_no, group=number, end=end)
            if verse_line is not None:
                if number == 1:
                    if first and first == prev_line_start:
                        verse_line["same_start"] = True
                    prev_line_start = first
                verse_line["end"] = end
            if first and first == prev_start:
                group["same_start"] = True
            if last and last == prev_end:
                group["same_end"] = True
            prev_start, prev_end = first, last
            total["groups"] += 1
            for key in ("words", "russian_words", "vowels", "breath_review"):
                total[key] += group[key]
            if len(groups) < MAX_GROUPS:
                groups.append(group)
        if number:
            total["lines"] += 1
            if verse_line is not None and len(lines) < MAX_GROUPS:
                if prev_end and prev_end == prev_line_end:
                    verse_line["same_end"] = True
                prev_line_end = prev_end
                verse_line.update(stanza=stanza, groups=number)
                lines.append(verse_line)
    report = {
        "totals": total,
        "groups": groups,
        "omitted_groups": total["groups"] - len(groups),
    }
    if verse:
        report.update(verse_lines=lines, omitted_lines=total["lines"] - len(lines))
    return report, frequencies


def _metadata(verse: bool, threshold: int) -> dict:
    return {
        "tool_version": __version__,
        "method_id": "slovodel.delivery",
        "method_version": METHOD_VERSION,
        "mode": "verse" if verse else "speech",
        "breath_review_above_vowels": threshold,
        "warnings": [
            "ORTHOGRAPHIC_HEURISTICS_ONLY", "NO_AUDIO_OR_DURATION_MEASURED",
            "NO_AUTOMATIC_STRESS_ASSIGNMENT", "MANUAL_REVIEW_REQUIRED",
        ],
    }


def analyze(text: str, *, verse: bool = False,
            breath_vowels: int = DEFAULT_BREATH_VOWELS) -> dict:
    """Single text, with no length-sensitive lexical index."""
    report, _ = _scan(text, verse, breath_vowels)
    return {**_metadata(verse, breath_vowels), **report}


def _indices(counts: Counter) -> dict:
    n = sum(counts.values())
    once = sum(freq == 1 for freq in counts.values())
    return {
        "iteration": round(n / len(counts), 6),
        "repeated_token_pct": round(100 * (n - once) / n, 6),
    }


def compare(before: str, after: str, *, verse: bool = False,
            breath_vowels: int = DEFAULT_BREATH_VOWELS) -> dict:
    """Compare equal nonzero word counts. Never truncate to force equality."""
    left, first = _scan(before, verse, breath_vowels)
    right, second = _scan(after, verse, breath_vowels)
    reason = None
    if not first or not second:
        reason = "NO_RUSSIAN_WORDS"
    elif any(left["totals"][k] != right["totals"][k] for k in ("words", "russian_words")):
        reason = "UNEQUAL_WORD_COUNTS"
    lexical = {
        "method_id": "mistrik.guiraud.russian_wordforms",
        "status": "unavailable" if reason else "reproducible",
        "reason": reason,
        "before": None if reason else _indices(first),
        "after": None if reason else _indices(second),
    }
    return {
        **_metadata(verse, breath_vowels),
        "before": left, "after": right, "lexical_comparison": lexical,
    }
