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
    l,r = [_LINK.sub(" ",t.replace("ё","е")) for t in (a,b)]
    flags.update(_opposed(l,r))
    hard=set(_conflicts(l,r))
    flags.update(hard)
    return [dict(kind=k,severity="blocker" if k in hard else "review",before_count=1,after_count=1,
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

# Contrast checks for statements about the same thing. Where the participant
# or base is unclear, surface a question instead of silently inferring a fact.
_MOVES = (
    (r"покупаем|купим|скупаем|выкупаем|выкупим|покупаю|куплю",
     r"продаем|продадим|продаю|продам|реализуем"),
    (r"дороже|выше|дольше|больше|быстрее|чаще|раньше|старше|лучше",
     r"дешевле|ниже|короче|меньше|медленнее|реже|позже|младше|хуже"),
    (r"принял[аи]?|согласил(?:ся|ась|ись)|одобрил[аи]?|подтвердил[аи]?|разрешил[аи]?",
     r"отклонил[аи]?|отказал(?:ся|ась|ись)?|отверг(?:ла|ли)?|запретил[аи]?|опроверг(?:ла|ли)?"),
    (r"возможно|наверное|вероятно|видимо|предполага[а-я]+|похоже|предположительно",
     r"точно|безусловно|определенно|доказано|достоверно|несомненно"),
)
_MOVES = tuple(re.compile(r"\b("+a+r")\b|\b("+b+r")\b") for a,b in _MOVES)
_AMOUNT = re.compile(r"(?<![\d:])\b(?:\d{1,3}(?:[ \u00a0\u202f]\d{3}){1,3}|\d{1,9})\b(?!:\d)")
_FIRST = re.compile(r"\b(?:я\s+(?:об|вы)играл[а]?|(?:у\s+меня|меня)\s+(?:победил|обыграл|выиграл)[а]?|"
                    r"(?:победил|обыграл|выиграл)[а]?\s+(?:у\s+)?меня|я\s+(?:победил|проиграл)[а]?)\b")
_SIDE = re.compile(r"\b(?:входит|входят|включены?|включена|включено|оплачивается|оплачиваются|оплатить)\b")


def _terms(text):
    return {w[:5] for w in _WORD.findall(text) if len(w)>=4 and w not in _IGNORE}


def _local_relations(s):
    out=defaultdict(set)
    # Discard repeated anchors. A reciprocal exchange across two separate
    # clauses remains visible when the second predicate is omitted.
    for sentence in re.split(r"[.!?;\n]+|,\s+(?:а|зато|но|тогда как)\s+",s):
        nums=_AMOUNT.findall(sentence)
        if len(nums)==1:
            for term in _terms(sentence):
                out[term].add("".join(nums[0].split()))
    return out


def _side(s):
    out=defaultdict(set)
    for part in _CLAUSE.split(s):
        hits=list(_SIDE.finditer(part))
        if len(hits)!=1:
            continue
        hit=hits[0]
        if hit[0].startswith(("оплач","оплат")):
            if "отдельно" not in part or "не " in part:
                continue
            included=False
        else:
            included=not part[:hit.start()].endswith("не ")
        for term in _terms(part)-{hit[0][:5],"цену","цена","стои","стоим","отдел","тариф","пакет","сумму"}:
            out[term].add(included)
    return out


def _opposed(a,b):
    if not _terms(a) & _terms(b):
        return
    for i,pat in enumerate(_MOVES):
        left,right=[{m.lastindex for m in pat.finditer(t)} for t in (a,b)]
        if len(left)!=1 or len(right)!=1 or left==right:
            continue
        if i==1 and not all(re.search(r"\b(?:чем|сравнению|раз[аы]?|на)\b",t) for t in (a,b)):
            continue
        yield ("trade_direction","comparison_sign","response_status","stated_confidence")[i]
    def outcome(t):
        claims = _FIRST.findall(t)
        if len(claims)==1:
            return claims[0].startswith("я ") and "проиграл" not in claims[0]
    if {outcome(a),outcome(b)}=={True,False}:
        yield "outcome_role"


def _conflicts(a,b):
    if _swap(_local_relations(a),_local_relations(b)):
        yield "amount_binding"
    # Opposite placement of two surviving conditions cannot be inferred
    # from the overall frequency of "only" or from the number of dates.
    for pattern in [r"\b(до|после|перед)\s+([а-я]{4,})",r"\b(без|включая|кроме)\s+([а-я]{4,})"]:
        left,right=defaultdict(set),defaultdict(set)
        for mapping,s in [(left,a),(right,b)]:
            for marker,key in re.findall(pattern,s):
                mapping[key[:5]].add(marker)
        if _swap(left,right):
            yield "condition_binding"
    x,y=_side(a),_side(b)
    if any(len(x[k])==len(y[k])==1 and x[k]!=y[k] for k in x.keys()&y.keys()):
        yield "fee_inclusion"


def _complement(s):
    # Only a single, unconditional percentage of the regular price.
    if len(re.findall(r"\d+",s))!=1 or re.search(
            r"\b(?:до|от|около|почти|более|примерно|аванс|доход|не|кешбэк|предоплат[а-я]*)\b",s):
        return None
    pct=re.search(r"\b(\d{1,2})\s*%",s)
    if not pct or s.count("%")!=1:
        return None
    n=int(pct[1])
    if re.search(r"\bскидк[аиуойе]+\s+\d{1,2}\s*%",s):
        return (100-n,"discount")
    if (re.search(r"\b(?:плат[яи][тме]+|платить|заплат[а-я]+|оплат[а-я]+)\b",s) and
            re.search(r"%\s+(?:от\s+)?(?:обычной|полной|стандартной|исходной)\s+(?:цены|стоимости)\b",s)):
        return (n,"paid")
    return None


def review_only(a,b,left,right):
    """Narrow equivalences, never a permission to publish."""
    if max(len(a),len(b))>_LIMIT:
        return set()
    a,b=[t.casefold().replace("ё","е") for t in (a,b)]
    soft=set()
    # Replacing a single separately paid service with an explicit exclusion
    # can share a verb with other included services. Check both service keys
    # and disallow any other change to the set of negations.
    old_side,new_side=_side(a),_side(b)
    if (re.search(r"\bоплачива(?:ется|ются)\s+отдельно\b",a)
            and re.search(r"\bне\s+вход(?:ит|ят)\b",b)
            and not re.search(r"\b(?:не|ни|нет|без)\b",a)
            and len(re.findall(r"\b(?:не|ни|нет|без)\b",b))==1
            and {k for k,v in old_side.items() if v=={False}}
            and {k for k,v in old_side.items() if v=={False}}==
                {k for k,v in new_side.items() if v=={False}}
            and all(old_side[k]==new_side.get(k) for k in old_side)
            and not any(len(v)>1 for v in new_side.values())):
        soft.add("polarity")
    # Pronoun in a fixed expression, not a counted item.
    expr=r"\bодно (?:с другим|от другого|и то же)\b"
    if (right["number_word"]-left["number_word"]==Counter({"1":1}) and
            not left["number_word"]-right["number_word"]
            and len(re.findall(expr,b))==len(re.findall(expr,a))+1):
        soft.add("number_word")
    first,last=_complement(a),_complement(b)
    if (first and last and first[0]==last[0] and first[1]!=last[1] and
            len(_terms(a)&_terms(b))>=2 and left["money"]==right["money"] and
            all(sum(z["quantity"].values())==1 for z in (left,right)) and
            all(all(not n or (k.startswith("role:") and k.endswith(":discount"))
                    for k,n in z["commercial_term"].items()) for z in (left,right))):
        soft.update(("quantity","commercial_term"))
    # Identical local denominator is mandatory. A missing group still blocks.
    for word,n in (("половина","50"),("четверть","25"),("пятая часть","20")):
        m=re.search(r"\b"+word+r"\s+((?:этих\s+)?[а-я]{4,})\b",a)
        if (m and re.search(r"\b"+n+r"\s*%\s+(?:из\s+)?"+re.escape(m[1])+r"\b",b)
                and right["quantity"]-left["quantity"]==Counter({n+" %":1})
                and not left["quantity"]-right["quantity"] and "%" not in a):
            soft.add("quantity")
    return soft
