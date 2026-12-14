"""Short-text contrast cues. All matches require editorial review.

Only compare evidence that is present on both sides. A mismatch is not
a semantic parse. Never copy text, names or snippets into a finding.
"""
from collections import Counter, defaultdict
import re
import unicodedata

_LIMIT = 8192
_WORD = re.compile(r"[а-яё]+")
_STRESSED = re.compile(r"(?<![а-яё\u0301])([а-яё]+\u0301[а-яё]*)(?![а-яё\u0301])")
_CLAUSE = re.compile(r"[.!?;\n]+|,\s*(?:(?:но|а|зато)\s+)?")
_DAY = re.compile(r"\b(?:понедельник|вторник|сред[ауые]|четверг|пятниц[ауые]|суббот[уаые]|воскресень[еяю])\b")
_WHEN = re.compile(r"\b(?:\d{1,2}:\d\d|\d{1,2}\s+(?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря))\b")
_IGNORE = frozenset(("среда среду когда чтобы только кроме этого также тогда если затем "
                     "копию письмо потом нужно можно перед после ранее начиная позднее "
                     "включительно время только вместо момент прямо раньше").split())
_ORIGIN = re.compile(r"\b(?:после|с\s+(?:момента|даты|дня)|со\s+дня|от\s+даты)\s+([а-я]{4,})")
_BASE = re.compile(r"\b(?:из\s+(?:всех\s+)?тех,\s*кто\s+|(?:половина|треть|четверть|большинство|каждый\s+второй|доля|\d+\s*(?:%|процент[а-я]*))\s+(?:из\s+)?)([а-я]{4,})")
_RATE = re.compile(r"(?:\bна\s+)?\b(\d+(?:[.,]\d+)?)\s*(процентн[а-я]*\s+пункт[а-я]*|процент[а-я]*|%|п\.\s?п\.)")
_AGE = re.compile(r"\b(от|с|старше|младше|больше|свыше|более|не\s+моложе|не\s+менее|минимум|исполнилось)\s+(\d+)\b(\s+(?:лет|года?|годика)\b)?")
_ATTITUDE = re.compile(r"\b(?:по\s+(мнению|расчетам|оценке|словам|данным)|как\s+(сообщил[аи]?|предположил[аи]?))\b")
_PROMISE = re.compile(r"\b(обещ[а-я]+|планир[а-я]+|хотел[аи]?|намерен[аы]?|гарантир[а-я]+)\s+([а-я]{3,}(?:ть|ться))\b")
_NEG = re.compile(r"\b([а-я]{2,}(?:ть|ться))([,.:;!?—\s]*)нельзя([,.:;!?—\s]*)([а-я]{2,}(?:ть|ться))\b")
_ROLE = re.compile(r"\b([а-я]{3,}?(?:тор|тель|граф|чик|щик|ист|ант|олог|жер|арь|ник|ер|ент|ец|ор|ич))(а|у|ю|я)?\b")
_MONEY = re.compile(r"\b([а-я]{3,})\s*[—–:-]\s*(\d[\d ]{0,14})\s*(?:руб|₽|€|\$)")
_COPY = re.compile(r"\b(?:в\s+копи[юи]|копи[яю])\b")
_LINK = re.compile(r"(?:https?://|www\.)\S+|\S+@\S+")
_TIMES = re.compile(r"\b\d{1,2}:\d{2}\b")


def _modal(value):
    return "commit" if value.startswith(("обещ","гарантир")) else "intend"


def _index(text):
    index = defaultdict(lambda: defaultdict(set))

    def put(kind, anchor, value):
        index[kind][anchor].add(value)

    for word in _STRESSED.findall(unicodedata.normalize("NFC", text.casefold())):
        put("reading", word.replace("\u0301", ""), word.index("\u0301"))
    s = _LINK.sub(" ", text.casefold()).replace("ё", "е")
    for first,l,r,last in _NEG.findall(s):
        if bool(l.strip()) != bool(r.strip()):
            put("negation_scope", (first, last), bool(l.strip()))
    for num, unit in _RATE.findall(s):
        put("ratio_base", num, "пункт" in unit or unit.startswith("п."))
    for prefix,n,years in _AGE.findall(s):
        if prefix == "с" and not years:
            continue
        put("boundary", n, "strict" if prefix in {"старше","больше","более","свыше"} else
            "under" if prefix == "младше" else "inclusive")
    for att,verb in _ATTITUDE.findall(s):
        put("evidence_type", "source", att or verb[:6])
    for verb,event in _PROMISE.findall(s):
        put("commitment", event, _modal(verb))
    for event in _ORIGIN.findall(s):
        put("time_origin", "start", event[:5])
    explicit = re.findall(r"\bиз тех,\s*кто\s+([а-я]{4,})",s)
    for item in explicit or _BASE.findall(s):
        if item not in {"была", "были", "было", "стали", "больше", "меньше", "всех"}:
            put("ratio_base", "population", item[:5])
    for part in _CLAUSE.split(text):
        names = {w for w in re.findall(r"\b[А-ЯЁ][а-яё]{2,}\b",part) if w.lower() not in _IGNORE}
        actions = re.findall(r"\b[а-яё]{2,}(?:ил[аи]?|ал[аи]?|ел[аи]?|ол[аи]?|ял[аи]?)\b",part.lower())
        if len(actions)==1:
            for name in names:
                put("byline",name,actions[0])
    for name,value in _MONEY.findall(s):
        put("term_binding", name, value.replace(" ", ""))
    for name,case in _ROLE.findall(s):
        put("case_role", name, "subject" if not case else "to" if case in {"у","ю"} else "of")
    for unit in _CLAUSE.split(s):
        anchors = [d[:4] for d in _DAY.findall(unit)] + _WHEN.findall(unit)
        if _COPY.search(unit):
            anchors.append("cc")
        if len(anchors)!=1:
            continue
        for word in _WORD.findall(_DAY.sub("", _WHEN.sub("", unit))):
            if word not in _IGNORE and len(word)>=4:
                key = word.rstrip("аеиоуыюяь")[:6]
                if len(key)>=3:
                    put("term_binding", key, anchors[0])
    for sentence in re.split(r"[.!?;\n]",s):
        cue = re.search(r"\b(из-за чего|из-за этого|из-за|потому что|поэтому|так что)\b",sentence)
        if cue and sentence[:cue.start()].strip():
            effect = cue[1] not in {"из-за","потому что"}
            for part,role in [(sentence[:cue.start()],effect),(sentence[cue.end():],not effect)]:
                for word in _WORD.findall(part):
                    if len(word)>=5 and word not in _IGNORE:
                        put("causal_link",word[:5],role)
    return index


def _swap(left, right):
    changes = [(next(iter(a)), next(iter(right[k]))) for k,a in left.items()
               if len(a)==1 and len(right.get(k,()))==1 and a!=right[k]]
    edges = set(changes)
    return any((b,a) in edges for a,b in changes)


def findings(before,after):
    if before==after or max(len(before),len(after))>_LIMIT:
        return []
    a,b = [unicodedata.normalize("NFC",s.casefold()) for s in (before,after)]
    x,y = _index(before), _index(after)
    flags = set()
    for kind in x.keys() & y.keys():
        if kind in {"case_role","term_binding","causal_link","byline"}:
            if _swap(x[kind],y[kind]):
                flags.add("term_binding" if kind=="byline" else kind)
        elif any(len(old)==1 and len(y[kind].get(k,()))==1 and old!=y[kind][k]
                 for k,old in x[kind].items()):
            flags.add(kind)
    if re.search(r"\bвсё\b",a) and not re.search(r"\bвсё\b",b) and (
            len(re.findall(r"\bвсе\b",a)) < len(re.findall(r"\bвсе\b",b))):
        flags.add("reading")
    if _COPY.search(a) and _COPY.search(b):
        old = {k for k,v in x["term_binding"].items() if v=={"cc"}}
        new = {k for k,v in y["term_binding"].items() if v=={"cc"}}
        if (any(k in b for k in old-new) and any(k in a for k in new-old)):
            flags.add("case_role")
    if (re.search(r"\b(?:пара|пару|об[ае]|вместе)\b",a) and
            re.search(r"\b(?:кажд[а-я]*|за один|поштучно)\b",b)
            and all(re.search(r"\d\s*(?:₽|руб)",s) for s in (a,b))):
        flags.add("unit_scope")
    if re.search(r"\b(?:не все|не каждый)\b",a) and re.search(r"\b(?:ни один|никто)\b",b):
        flags.add("negation_scope")
    # Same quote moved between sentences is allowed. Literal rewrites are not.
    quotes = [Counter(re.findall(r"«([^«»\n]{1,512})»", s)) for s in (before,after)]
    if quotes[0] and quotes[0]-quotes[1]:
        flags.add("quoted_text")
    return [dict(kind=k,severity="review",before_count=1,after_count=1,
                 removed_count=1,added_count=1) for k in sorted(flags)]


def repeated_clock(a,b):
    """Two explicit adjacent time intervals become one and a back-reference."""
    if max(len(a),len(b))>_LIMIT:
        return False
    old,new = _TIMES.findall(a),_TIMES.findall(b)
    if len(new)!=1 or old!=new*2:
        return False
    # Reconciliation needs a different participant in each interval,
    # retained on the same side of the time point.
    def sides(s):
        groups = [set(),set()]
        for part in _CLAUSE.split(s.casefold()):
            part = part.strip()
            for n,prefix in enumerate((r"до\s+(?:этого времени|\d\d?:\d\d)",r"(?:начиная\s+)?с\s+\d\d?:\d\d")):
                if re.match(prefix,part):
                    groups[n].update(w[:5] for w in _WORD.findall(part)
                                     if len(w)>=5 and w not in _IGNORE and w.endswith(("у","ю","е","ик","ор","ер","ж","ец","ль")))
        return groups
    p,q = sides(a)
    r,t = sides(b)
    if not ((p-q)&(r-t) and (q-p)&(t-r)) or ((p-q)&(t-r) or (q-p)&(r-t)):
        return False
    stamp = re.escape(new[0])
    return bool(re.search(r"\bдо\s+"+stamp,a,re.I) and re.search(r"\bс\s+"+stamp,a,re.I)
                and re.search(r"\bс\s+"+stamp,b,re.I)
                and re.search(r"\bдо\s+этого\s+времени\b",b,re.I)
                and re.findall(r"\d+",_TIMES.sub("",a))==re.findall(r"\d+",_TIMES.sub("",b)))
