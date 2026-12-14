"""A8: bounded Russian edit checks, with no source fragments in the result.

Look for a small number of local contrasts, not semantic equivalence.
Each key represents a whole local relation, never global conjunction counts.
"""
from __future__ import annotations

from collections import Counter
import re

_WORDS = re.compile(r"[^\W_]+")
_PART = re.compile(r"[.!?;:\r\n]+|,\s*(?:но|зато|а)\s+")
_CONTACT = re.compile(r"(?:https?://|www\.)\S+|(?<![\w.+-])[\w.+-]+@[\w.-]+")
_PLAN = re.compile(
    r"(?:планиру(?:ю|ем|ете|ешь|ет|ют|ется|ются)|планировал[аио]?|"
    r"собира(?:юсь|емся|ются|ется|етесь)|намерен[аыо]?|"
    r"наде(?:юсь|емся|ется|ются)|рассчитыва(?:ю|ем|ют|ет))"
)
_HEDGES = set("можно может могут можем возможно предположительно вероятно "
              "хотим хотели ожидаем ожидается предварительно ориентировочно "
              "планах собирались если не пока ли".split())
# Closed families. Avoid inferring arbitrary Russian conjugations by chopping
# suffixes. Unknown actions with a lost plan marker still receive a review.
_ACTIONS = {
    "открыть": "открою откроем откроет откроют откроете откроется откроются открыли",
    "запустить": "запущу запустим запустит запустят запустится запустили",
    "начать": "начну начнем начнет начнут начнется начнутся начали",
    "закончить": "закончу закончим закончит закончат закончили",
    "завершить": "завершу завершим завершит завершат завершили",
    "провести": "проведу проведем проведет проведут пройдет провели",
    "выпустить": "выпущу выпустим выпустит выпустят выйдет выпустили",
    "выплатить": "выплачу выплатим выплатит выплатят выплатили",
    "вернуть": "верну вернем вернет вернут вернули",
    "отправить": "отправлю отправим отправит отправят отправили",
    "передать": "передам передадим передаст передадут передали",
    "доставить": "доставлю доставим доставит доставят доставили",
    "получить": "получу получим получите получит получат получили",
    "согласовать": "согласуем согласую согласуют согласует",
    "пригласить": "приглашу пригласим пригласит пригласят",
    "подписать": "подпишу подпишем подпишут подпишет",
    "ответить": "отвечу ответим ответят ответит",
    "принять": "приму примем примут примет",
    "подготовить": "подготовлю подготовим подготовят подготовит",
    "рассмотреть": "рассмотрю рассмотрим рассмотрят рассмотрит",
    "добавить": "добавлю добавим добавит добавят добавили",
    "сделать": "сделаю сделаем сделает сделают сделали",
    "ввести": "введу введем введет введут ввели",
    "обновить": "обновлю обновим обновит обновят обновили",
    "повысить": "повышу повысим повысит повысят повысили",
    "снизить": "снижу снизим снизит снизят снизили",
}
_FINITE = {form: action for action, forms in _ACTIONS.items() for form in forms.split()}
_INF = set(_ACTIONS) | {"открыться", "начаться"}
_ALIAS = {"открыться": "открыть", "начаться": "начать"}
_GOODS = re.compile(
    r"(тираж|заказ|посылк|товар|документ|груз|письм|отчет|договор|"
    r"ссылк|сообщени|уведомлени|заявк|билет|макет|подарок|подарк|сертификат|файл|материал|счет|книг|образец)"
    r"(?:а|у|ом|е|и|ы|ов|ам|ами|ах|ой|ю|ок|о|я)?"
)
_HANDOFF = re.compile(r"(?:передач[аеуи]|отправк[аеуи]|отгрузк[аеуи]|сдадим|отгрузим|выслали|вышлем)")
_DELIVERED = {"доставлен", "доставлена", "доставлено", "доставлены", "придет", "поступит"}
_CONNECT = {"и": "all", "или": "any", "либо": "any"}
_REQUIRE = set("для нужно нужен нужна нужны надо обязан обязаны должны должен "
               "должна необходимо необходим необходима необходимы если при после "
               "требуется требуются достаточно чтобы условие условия только".split())
_IMPERATIVE = re.compile(r"[а-я]{3,}(?:ите|йте|ьте)")
_EXCEPT = {"кроме", "исключая", "исключением"}
_FILLER = set("будем будет будут было была были вместе также сначала затем "
              "после этого теперь пятницу субботу воскресенье понедельник вторник "
              "среду четверг завтра сегодня скоро уже именно наш наша ваши этого "
              "только команда компания".split())


_NORMALIZE = {"пройдите": "пройти", "заполните": "заполнить", "предъявите": "предъявить",
              "отправьте": "отправить", "подпишите": "подписать", "приложите": "приложить",
              "внесите": "внести", "укажите": "указать", "оплатите": "оплатить",
              "подтвердите": "подтвердить", "покажите": "показать", "оставьте": "оставить"}
_SKIP = _FILLER | _HEDGES | {"вчера", "послезавтра"}


_FORMS = {
    "звонка":"звонок", "письма":"письмо", "паспорта":"паспорт",
    "пропуска":"пропуск", "билета":"билет", "чека":"чек",
    "квитанции":"квитанция", "справки":"справка", "заявки":"заявка",
    "документа":"документ", "подписи":"подпись", "согласия":"согласие",
}


def _relation(words, i):
    """Match the two neighbouring content words; never cross another choice."""
    def side(step):
        for delta in range(1, 5):
            j = i + step * delta
            if not 0 <= j < len(words) or words[j] in _CONNECT:
                break
            if words[j] not in _FILLER and len(words[j]) >= 3:
                return _NORMALIZE.get(words[j], words[j])
        return None

    a, b = side(-1), side(1)
    # A genitive after «достаточно» can become a nominative after «нужны».
    # Only normalize explicit pairs, no global suffix removal.
    a, b = _FORMS.get(a, a), _FORMS.get(b, b)
    if a and b and a != b:
        return tuple(sorted((a, b)))
    return None


def _scan(text):
    plans, asserted, sent, received = Counter(), Counter(), Counter(), Counter()
    links, exceptions = Counter(), Counter()
    required = set()
    for part in _PART.split(_CONTACT.sub(" ", text.casefold().replace("ё", "е"))):
        words = _WORDS.findall(part)
        for i, word in enumerate(words):
            if word in _CONNECT:
                key = _relation(words, i)
                if key:
                    links[key, _CONNECT[word]] += 1
                    near = words[max(0, i-10):i+8]
                    if _REQUIRE.intersection(near) or any(_IMPERATIVE.fullmatch(w) for w in near):
                        required.add(key)
            if word in _EXCEPT and (word != "исключением" or (i and words[i-1] == "за")):
                if words[i+1:i+2] != ["того"]:
                    exceptions[tuple(words[i+1:i+2])] += 1
            plan = bool(_PLAN.fullmatch(word))
            verb = _FINITE.get(word)
            if not (plan or verb or word in _DELIVERED or _HANDOFF.fullmatch(word)):
                continue
            if plan:
                action = next((w for w in words[i+1:i+7] if w in _INF), None)
                if not action:
                    plans[None, None] += 1
                    continue
                pos = words.index(action, i+1, i+7)
                verb = _ALIAS.get(action, action)
            else:
                pos = i
            nearby = words[max(0, pos-6):pos+7]
            # One close content anchor. Prefer the object after the verb.
            anchor = next((w for w in words[pos+1:pos+5] + words[max(0, i-4):i][::-1]
                           if len(w) >= 4 and w not in _SKIP
                           and w not in _FINITE and not _PLAN.fullmatch(w)), None)
            if plan:
                plans[verb, anchor] += 1
                continue
            if _HEDGES.intersection(nearby) or any(_PLAN.fullmatch(w) for w in nearby):
                continue
            if verb:
                asserted[verb, anchor] += 1
            # A carrier receiving a shipment is not a customer receiving it.
            if verb in ("отправить", "передать") or _HANDOFF.fullmatch(word):
                bucket = sent
            elif verb in ("доставить", "получить") or word in _DELIVERED:
                if verb == "получить" and {"курьер", "перевозчик", "курьеры"}.intersection(nearby):
                    continue
                bucket = received
            else:
                continue
            goods = {m[1] for w in nearby if (m := _GOODS.fullmatch(w))}
            if len(goods) == 1:
                bucket[goods.pop()] += 1
    return plans, asserted, sent, received, links, required, exceptions


def changes(before: str, after: str) -> list[dict]:
    if before == after:
        return []
    p, a, s, r, links, req, exc = _scan(before)
    p2, a2, s2, r2, links2, req2, exc2 = _scan(after)
    result = []

    def report(kind, old, new, removed, added, block):
        result.append(dict(kind=kind, severity="blocker" if block else "review",
                           before_count=old, after_count=new,
                           removed_count=removed, added_count=added))

    lost, new_assertions = p - p2, a2 - a
    if lost:
        matches = lost & new_assertions
        certain = any(anchor and p[key, anchor] == a2[key, anchor] == 1
                      for key, anchor in matches)
        report("intent", p.total(), p2.total(), lost.total(), (p2-p).total(), certain)
    arrivals = s & (r2 - r)
    if arrivals:
        report("delivery_stage", s.total()+r.total(), s2.total()+r2.total(),
               ((s-s2) & arrivals).total(), arrivals.total(),
               any(s[k] == r2[k] == 1 and not s2[k] for k in arrivals))
    lost_links, added_links = links - links2, links2 - links
    flipped = [key for key, op in lost_links
               if (key, "any" if op == "all" else "all") in added_links]
    if flipped:
        report("condition_logic", links.total(), links2.total(), len(flipped), len(flipped),
               any(k in req or k in req2 for k in flipped))
    if exc != exc2:
        report("exception_scope", exc.total(), exc2.total(), (exc-exc2).total(),
               (exc2-exc).total(), bool(exc and not exc2))
    return result
