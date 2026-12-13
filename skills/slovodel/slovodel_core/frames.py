"""Sparse cross-clause comparisons. All extracted values stay local.

These hints support a human or model reading the two originals. They must not
turn a change in noun case or an elliptic construction into automatic rejection.
"""
from __future__ import annotations

from collections import defaultdict
import re


_BOUND = re.compile(r"[.!?;\n]+|,\s*(?:а|зато|но|тогда как)\s+")
_WORD = re.compile(r"[а-я]+|\d+")
_DROP = frozenset(("чтобы который которые если только лишь тоже также когда теперь "
                  "будет будут было была были прежде затем сначала кроме этого "
                  "после может можно нужно надо таким потом этого более менее "
                  "через перед пока между этот сможете уже очень находится").split())
_SPEECH = re.compile(r"(?:сказ|скаж|говор|расскаж|переда|предлож|отклони|отверг|ответ"
                     r"|реши|разреш|запрет|заявил|заявля|соглас|подтверд|отправ|поруч|"
                     r"перед|выда|покаж|сообщ|спрос|пообещ|обещ|проси|попрос)[а-я]*")
_ROLES = re.compile(r"(?:переда|отправ|подар|вруч|выда|разда|доста|перечисл|"
                    r"плат|верн|присла|дар|показа|переве|поруч|назнач|"
                    r"направ|продал|купил|взял|отдал|передал|принима|осмотр|"
                    r"утверд|провер|выполн|соглас|одобр|выбир|замен|ремонтир|"
                    r"отмен|подпис|принял|подготов|изготов|открыл|обслуж|передал|передаст)[а-я]*")
_CASE = re.compile(r"(?:ого|ему|ому|ами|ыми|ной|ная|ную|иях|ии|ей|ую|ой|ам|ом|ю|у|а|е|и|ы|я)$")
_TARIFF = re.compile(r"\b(?:с|за|на)\s+(?:вс[еюь]\s+|кажд[а-я]+\s+|одн[а-я]+\s+)?([а-я]{4,})")
_PER = frozenset("человека пассажира гостя посетителя участника персону сотрудника ученика билет штуку экземпляр".split())
_TOTAL = frozenset("группы группу заказа заказ машину машины команду команды семью семьи компанию компании номер номера партию партии зал зала комплект комплекта".split())
_CAUSE = re.compile(r"\b(?:благодаря|вследствие|из-за|потому\s+что|причин[аы]|причиной|"
                    r"по\s+причине|объяснил[аио]?|вызван[аоы]?|за\s+счет)\b")
_EFFECT = re.compile(r"\b(?:поэтому|из-за\s+этого|в\s+результате|так\s+что|следовательно|привел[аои]?\s+к)\b")
_EXCLUSIVE = frozenset(("только","лишь","исключительно"))
_BUY = frozenset(("отдельно","дополнительно","доплата","доплачивать","доплатить"))
_NOCOST = frozenset(("самостоятельно","отдельно","дополнительно","можно","входит","входят","предлагается"))
_REASONS = re.compile(r"\b(?:поэтому|причин[а-я]+|потому|благодаря|из-за|"
                      r"вследствие|вызван[а-я]*|объясн[а-я]*|привел[а-я]*)\b")
_STRICT = re.compile(r"\b(не\s+менее|не\s+более|не\s+меньше|не\s+больше|больше|"
                     r"меньше|свыше|более|менее|минимум|максимум|от|до|ровно)\s+(\d+)\b")
_THRESHOLD = {"свыше":"gt","больше":"gt","более":"gt","меньше":"lt","менее":"lt",
              "не менее":"ge","не меньше":"ge","минимум":"ge","от":"ge","не более":"le",
              "не больше":"le","до":"le","максимум":"le","ровно":"eq"}


def _key(word):
    base = _CASE.sub("",word)
    return (base if len(base)>=3 else word).rstrip("ь")[:5]


def _content(words):
    return {_key(w) for w in words if len(w)>=4 and w not in _DROP}


def _links(text):
    """Undirected content pairs within a proposition, limited to nearby words."""
    links, keys, actions, speakers = set(), set(), set(), set()
    special = defaultdict(set)
    for clause in _BOUND.split(text):
        words = _WORD.findall(clause)
        if not words:
            continue
        if _REASONS.search(clause):
            reason = _CAUSE.search(clause)
            effect = _EFFECT.search(clause)
            if effect and (not reason or effect.start()<=reason.start()):
                cause = clause[:effect.start()]
            elif reason:
                cause = re.sub(r"^\s*того,?\s*что\s*", " ", clause[reason.end():]).split(",",1)[0]
            else:
                cause = ""
            special["cause"].update(_content(_WORD.findall(cause)))
        for i,word in enumerate(words):
            if word in _EXCLUSIVE:
                special["scope_limit"].update(_content(words[i+1:i+3]))
            if word in _BUY and len(words)<=18:
                special["inclusion"].update(_content(
                    w for w in words if w not in _NOCOST and not w.startswith(
                        ("купит","оплач","плат","прода","приобр","заказ","доплат"))))
            if _SPEECH.fullmatch(word):
                # Who is being addressed? Datives may come before the verb.
                special["recipient"].update(
                    _key(w) for w in words[max(0,i-2):i+3]
                    if w != word and len(w)>=4 and w.endswith(("у","ю","е"))
                    and w not in _DROP)

                speakers.add(_key(word))
            if _ROLES.fullmatch(word):
                actions.add(_key(word))
        # An action or quoted speaker in one half can be elided in the other.
        # Keep the second half even if it has no verb.
        if len(words)<=32:
            items = [_key(w) for w in words if len(w)>=4 and w not in _DROP]
            keys.update(items)
            for i,word in enumerate(items):
                links.update(tuple(sorted((word,w))) for w in items[i+1:i+6] if w!=word)
    return links, keys, actions, speakers, special


def _unit(text):
    if not re.search(r"\d\s*(?:₽|руб|тыс)",text):
        return set()
    return {"each" if w in _PER else "total" if w in _TOTAL else _key(w)
            for w in _TARIFF.findall(text)
            if w not in {"месяц","неделю","часа","день","течение","время","момента"}}


def _signals(before, after):
    left,x,verbs,said,scope = _links(before)
    right,y,newverbs,spoken,news = _links(after)
    shared = x & y
    removed = {p for p in left-right if set(p)<=shared}
    added = {p for p in right-left if set(p)<=shared}
    if (removed and added and len(shared)>=4 and verbs & newverbs):
        # Detect terms redistributed across predicates, even if a repeated
        # predicate disappears after an em dash.
        yield "action_binding"
    if (verbs or said) and (newverbs or spoken) and len(shared)>=2:
        # A new explicit agent can be attached to a previously implicit action,
        # or a participant can disappear while the actions survive.
        old = x - verbs - said
        new = y - newverbs - spoken
        if (old-new and (removed or len(said)>1 or len(verbs)>1)
                and (said & spoken or verbs & newverbs or said and spoken)):
            yield "participant_role"
    # An actor attached to a second action can replace a pronoun referring
    # to the first recipient. Report the new link, not an asserted parse.
    if (verbs==newverbs and len(verbs)>1 and added and not removed
            and any(set(p)&verbs for p in added)):
        yield "participant_role"
    old_to, new_to = scope["recipient"], news["recipient"]
    if old_to and new_to and (old_to-new_to)&shared and (new_to-old_to)&shared:
        yield "participant_role"
    for kind in ("cause","scope_limit","inclusion"):
        a,b = scope[kind],news[kind]
        if not (a and b and a!=b):
            continue
        if kind == "cause":
            if not a & b or len(a-b) >= 2 or ((a-b) & shared and (b-a) & shared):
                yield kind
        elif (a-b) & shared or (b-a) & shared:
            yield kind
    old_unit,new_unit = _unit(before),_unit(after)
    if old_unit and new_unit and old_unit != new_unit:
        yield "billing_unit"
    if re.search(r"\b(?:из них|в том числе|включая|вход[яи]т)\b",before) and re.search(
            r"\b(?:прибав\w*|сверх|плюс|доплат\w*|отдельно|дополнительно)\b",after):
        if not (_BUY.intersection(_WORD.findall(before)) and scope["inclusion"] == news["inclusion"]):
            yield "inclusion"
    a = {n:_THRESHOLD[" ".join(word.split())] for word,n in _STRICT.findall(before)}
    b = {n:_THRESHOLD[" ".join(word.split())] for word,n in _STRICT.findall(after)}
    if any(a[n]!=b[n] for n in a.keys() & b.keys()):
        yield "threshold"


def changes(before, after):
    # No quadratic global sentence alignment. Count a contrast once per category.
    return sorted(set(_signals(before,after)))
