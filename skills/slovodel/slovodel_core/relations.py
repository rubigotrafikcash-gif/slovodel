"""Conservative Russian relation contrasts. Never return text or named entities.

Compare local predicates and their arguments before collapsing the evidence
into counts. Abstain on ambiguous parses. Only a narrow set of contrasts can
block a draft. Everything else still needs an editor's judgment.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

import re

from . import frames

_WORD = re.compile(r"[^\W_]+")
_SENT = re.compile(r"[.!?;\n\r]+|,\s*(?:но|зато|а)\s+")
_CONTACT = re.compile(r"(?:https?://|www\.)\S+|(?<![\w.+-])[\w.+-]+@[\w.-]+")
_TRANS = re.compile(
    r"(?:плачу|плат|заплат|выплат|перечисл|перевод|перевед|оплат|верн|компенсир|"
    r"переда|отправ|отосла|выда|предостав|"
    r"поруч|возмещ|направ|продал|покупа|заказал|одолж|выслал|"
    r"долж|перед|присла|присыл|высыла|показа|дар|вруча|возвращ)[а-я]{0,9}"
)
_ACTION = re.compile(
    r"(?:провер|соглас|оплач|оплат|подпис|отправ|присыл|переда|"
    r"готов|подготов|вед|пиш|заполн|редактир|отвеча|приним|назнач|"
    r"утвержд|подтвержд|подтверд|утверд|оформ|собира|обнов|"
    r"занима|выда|состав|достав|настро|созда|меня|отмен|брониру|"
    r"работа|провод|выбир|получ|одобр|выбра|изготов|заказ)[а-я]{0,10}"
)
_DATIVE = {"я": "мне", "мы": "нам", "вы": "вам", "ты": "тебе",
           "он": "ему", "она": "ей", "они": "им"}
_UNITS = set("после через до при во для без или либо как его это под "
             "уже что за где когда только еще если день часа дней рублей года "
             "срок вторник пятницу среду субботу воскресенье".split())
_TENSE = re.compile(r"[а-я]{3,}(?:ем|им|ете|ите|ет|ут|ют|ит|ат|ят|ется|ится|утся|ются|лся|лась|ли|л|ла)")
_WEAK = set("ориентировочно примерно приблизительно возможно вероятно предположительно "
            "предварительно ожидаем ожидается рассчитываем надеемся "
            "планируем собираемся предположим постараемся попробуем хотим может могут "
            "намерены планируется надеюсь планирую собираюсь постараюсь скорее".split())
_TIME = re.compile(r"(?:понедельник|вторник|сред[уя]|четверг|пятниц[ау]|суббот[ау]|"
                   r"воскресенье|завтра|сегодня|недел[юи]|месяц[ае]?|утром|вечером|час[а-я]*|\d+)")
_COMPARE = (
    ("выше", "ниже"), ("дороже", "дешевле"), ("больше", "меньше"),
    ("позже", "раньше"), ("лучше", "хуже"), ("дольше", "быстрее"),
    ("чаще", "реже"), ("вырос", "снизился"), ("выросла", "снизилась"),
    ("выросли", "снизились"), ("увеличилось", "уменьшилось"),
    ("увеличился", "уменьшился"),
)
_DIRECTIONS = {w: (i, sign) for i, pair in enumerate(_COMPARE)
               for sign, w in enumerate(pair)}
_PRICE = re.compile(r"(?:цен[ауеы]|стоимост[ьи]|тариф[ае]?|пакет[ае]?|оплат[ауые]|комплект[ае]?)")
_IN = re.compile(r"(?:вход[ия]т|включ[еа]н[а-я]*|включа[ею]т|включили|вошл[аои]?)")
_PAY = re.compile(r"(?:оплат[а-я]*|плат[а-я]*|оплач[а-я]*|доплат[а-я]*|сто[ия]т)")
_READY = re.compile(r"(?:готов[аыо]?|готовность|подготовлен[аыо]?|готовност[иью])")
_STAGE = {
    "dispatch": re.compile(r"(?:отправ[а-я]*|отгруз[а-я]*|вышл[а-я]*|отсыл[а-я]*)"),
    "delivery": re.compile(r"(?:достав[а-я]*|вруч[а-я]*)"),
    "issue": re.compile(r"(?:выда[а-я]*|выд[ау][а-я]*)"),
    "transfer": re.compile(r"(?:переда[а-я]*)"),
    "start": re.compile(r"(?:запус[а-я]*|нач[на][а-я]*|откры[а-я]*)"),
}
_PRICE_STOP = set("оплачивается оплачивают оплатить платить отдельно дополнительно "
                  "бесплатно требуется нужна без уже входит входят "
                  "включен включены включена включено включили также все стоимость "
                  "состав только помимо этой данного эту нее кроме услуг услуги".split())
_CUE = re.compile(r"\b(?:благодаря|вследствие|поэтому|из-за|потому\s+что|"
                  r"привел[аои]?\s+к|стало?\s+причиной|причин[аы]|за\s+счет)\b")
_IF = re.compile(r"\b(?:если|при\s+условии|только\s+при|при\s+наличии|в\s+случае|пока\s+не)\b")
_LIMIT = re.compile(r"\b(?:только|лишь|исключительно|единственно)\b")
_ORDER = {"до": 0, "перед": 0, "после": 1}
_NOISE = set("был была было были будет будут этом того для тут там всех все эти тот "
             "это наш наша ваш ваша можно надо нужно необходимо чтобы когда тем можем "
             "меня вами нас тебе вам кого они уже еще если после при или либо только".split())


def _dative(word):
    if word in _DATIVE:
        return _DATIVE[word]
    if len(word) < 4 or word in _UNITS or not word.isalpha():
        return None
    if word.endswith(("ий", "ия")):
        return word[:-1] + ("ю" if word.endswith("й") else "и")
    if word.endswith(("а", "я")):
        return word[:-1] + "е"
    if word.endswith(("ь", "й")):
        return word[:-1] + "ю"
    if word[-1] in "бвгджзклмнпрстфхцчшщ":
        return word + "у"
    return None


@dataclass
class _View:
    clauses: Counter = field(default_factory=Counter)
    transfers: Counter = field(default_factory=Counter)
    prices: Counter = field(default_factory=Counter)
    directions: Counter = field(default_factory=Counter)
    orders: Counter = field(default_factory=Counter)
    stages: Counter = field(default_factory=Counter)
    uncertainty: Counter = field(default_factory=Counter)
    markers: dict = field(default_factory=dict)


def _verb_key(word):
    if word in ("плачу", "платишь", "платим", "платите", "платит", "платят"):
        return "платить"
    if word in ("передам", "передаст", "передадим", "передадут", "передадите"):
        return "передать"
    if _TRANS.fullmatch(word) or _ACTION.fullmatch(word):
        return re.sub(r"(?:ем|им|ете|ите|ет|ут|ют|ит|ат|ят|ли|ла|ло|л)$", "", word)
    return word


def _track_actions(view, words):
    # A clause is a bag only *inside* a short proposition. Reordering two
    # whole propositions therefore costs nothing. Changing who did what does.
    if not 3 <= len(words) <= 24:
        return
    predicates = [i for i,w in enumerate(words) if _TRANS.fullmatch(w)]
    if predicates or any(_ACTION.fullmatch(w) for w in words):
        view.clauses[tuple(sorted(_verb_key(w) for w in words))] += 1
    if len(predicates) != 1:
        return
    i = predicates[0]
    # Reciprocal surface forms must be present in the other document. No
    # assumption that the first noun is the subject (free word order).
    for j in range(max(0,i-4), min(i+5,len(words))):
        if j == i or not (dative := _dative(words[j])):
            continue
        for k in range(max(0,i-4), min(i+5,len(words))):
            if k in (i, j) or words[k] in _UNITS:
                continue
            if words[k] in _DATIVE.values() or words[k].endswith(("у","ю","е","и")):
                view.transfers[_verb_key(words[i]), dative, words[k]] += 1


def _track_prices(view, words, stem):
    included = [i for i,w in enumerate(words) if _IN.fullmatch(w)]
    negated = any(i and words[i-1] == "не" for i in included)
    separate = (bool({"отдельно","дополнительно"}.intersection(words))
                and any(_PAY.fullmatch(w) for w in words))
    if not separate and not (included and any(_PRICE.fullmatch(w) for w in words)):
        return
    if "кроме" in words or len(included)>1 or (included and separate):
        return
    for w in words:
        if (len(w) >= 4 and w not in _PRICE_STOP and not _PRICE.fullmatch(w)
                and not _PAY.fullmatch(w) and not _IN.fullmatch(w) and not _TIME.fullmatch(w)):
            view.prices[stem(w), not (negated or separate)] += 1


def _track_direction(view, words):
    signs = [i for i,w in enumerate(words) if w in _DIRECTIONS]
    if len(signs) != 1 or "не" in words or len(words) > 40:
        return
    i = signs[0]
    group, sign = _DIRECTIONS[words[i]]
    # In a reversed comparison the two entities switch too. Keep their order
    # in the key instead of blindly counting occurrences of «меньше».
    rest = tuple(w for j,w in enumerate(words) if i != j and w != "чем")
    if rest:
        view.directions[(group,rest),sign] += 1


def _track_uncertainty(view, words):
    weak = any(w in _WEAK for w in words)
    if "не" in words or "ли" in words or "если" in words:
        return
    for w in set(words):
        if w not in _WEAK and (_TENSE.fullmatch(w) or _TIME.fullmatch(w)):
            view.uncertainty[w,weak] += 1


def _track_stage(view, words, stem):
    ready = any(_READY.fullmatch(w) for w in words)
    if {"не","если"}.intersection(words) or _WEAK.intersection(words):
        return
    for key, pattern in _STAGE.items():
        relevant = [w for w in words if pattern.fullmatch(w)]
        if len(relevant) != 1:
            continue
        if not ready and not _TENSE.fullmatch(relevant[0]):
            continue
        for w in words:
            if (len(w) >= 4 and w not in _NOISE and not _TIME.fullmatch(w)
                    and w not in relevant and not _READY.fullmatch(w)):
                view.stages[(key,stem(w)),ready] += 1

def _scan(text, stem):
    view = _View()
    text = _CONTACT.sub(" ", text.casefold().replace("ё","е"))
    view.markers = {name: sum(1 for _ in rx.finditer(text)) for name,rx in
                    (("cause",_CUE), ("requirement",_IF), ("scope_limit",_LIMIT))}
    # Identical local propositions have the same edges. Retain multiplicity
    # (especially for clause exchanges), without parsing them repeatedly.
    counts = Counter(_SENT.split(text))
    all_views = view
    for sentence, frequency in counts.items():
        view = all_views if frequency == 1 else _View()
        words = _WORD.findall(sentence)
        if not words:
            continue
        _track_direction(view, words)
        for i,w in enumerate(words[:-1]):
            if w in _ORDER and words[i+1] not in {"ним", "ней", "ними", "нами", "вами", "мной", "тобой"}:
                view.orders[words[i+1], _ORDER[w]] += 1
        for clause in sentence.split(","):
            part = _WORD.findall(clause)
            if not part:
                continue
            _track_actions(view, part)
            _track_uncertainty(view, part)
            if len(part) <= 24:
                _track_prices(view, part, stem)
                _track_stage(view, part, stem)
        if frequency > 1:
            for name in ("clauses","transfers","prices","directions","orders","stages","uncertainty"):
                target = getattr(all_views, name)
                for key,count in getattr(view, name).items():
                    target[key] += count * frequency
    return all_views


def _flips(left, right, only_loss=False):
    """Count anchors that moved exclusively from one side to the other."""
    hits = 0
    for key,side in left:
        if only_loss and not side:
            continue
        if not right[key,side] and not left[key,not side] and right[key,not side]:
            hits += 1
    return hits


def _exchanged(left, right):
    # Require the same vocabulary and size profile over multiple short clauses.
    if left == right or left.total()!=right.total() or left.total()<2:
        return False
    def shape(claims):
        words, lengths = Counter(), Counter()
        for claim, count in claims.items():
            lengths[len(claim)] += count
            for w in claim:
                words[w] += count
        return words, lengths
    return shape(left) == shape(right)


def changes(before, after, stem):
    if before == after:
        return []
    a, b = _scan(before, stem), _scan(after, stem)
    out = []

    def signal(kind, old, new, lost, added, hard=False):
        out.append(dict(kind=kind, severity="blocker" if hard else "review",
                        before_count=old, after_count=new,
                        removed_count=lost, added_count=added))

    # Reciprocal pairs only, so changing word order alone never flips a role.
    swapped = sum(1 for verb,actor,target in (a.transfers - b.transfers)
                  if actor != target and b.transfers[verb,target,actor]
                  and not a.transfers[verb,target,actor] and not b.transfers[verb,actor,target])
    if swapped:
        signal("participant_role", swapped, swapped, swapped, swapped, True)
    if _exchanged(a.clauses, b.clauses):
        moved = (a.clauses-b.clauses).total()
        # A rephrased clause can also move an adverb. Keep ambiguous cases soft.
        signal("action_binding", a.clauses.total(), b.clauses.total(), moved, moved)
    for name,left,right,hard in [
            ("inclusion", a.prices, b.prices, True),
            ("direction", a.directions, b.directions, True),
            ("time_order", a.orders, b.orders, True),
            ("readiness", a.stages, b.stages, True),
            ("certainty", a.uncertainty, b.uncertainty, False)]:
        n = _flips(left, right, only_loss=name == "certainty")
        if n:
            signal(name, left.total(), right.total(), n, n, hard)
    for kind,old in a.markers.items():
        new = b.markers[kind]
        if old != new:
            signal(kind, old, new, max(old-new,0), max(new-old,0))
    existing = {r["kind"] for r in out}
    # Avoid building a document-scale graph for a book. Local rules above
    # still apply to the entire input.
    if max(len(before),len(after)) <= 32768:
        texts = [_CONTACT.sub(" ", t.casefold().replace("ё","е")) for t in (before,after)]
        for kind in frames.changes(*texts):
            if kind not in existing:
                signal(kind, 1, 1, 1, 1)
    return out
