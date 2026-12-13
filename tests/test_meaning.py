"""Regression pairs for meaning, portability and the editor's responsibilities."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/slovodel"
sys.path.insert(0, str(SKILL))
from slovodel_core import __version__
from slovodel_core.fact_guard import check
from slovodel_core.meaning import changes
from slovodel_core.workflow import build


def doc(text):
    return text.encode(), text


class MeaningTests(unittest.TestCase):
    def risk(self, before, after, kind, severity="blocker"):
        data = check(before, after)
        self.assertIn((kind, severity), [(x["kind"], x["severity"]) for x in data["findings"]])
        self.assertFalse(data["publish_ready"])
        if severity == "blocker":
            self.assertEqual(data["decision"], "blocked")

    def test_loss_of_intent(self):
        for a,b in [
            ("Планируем открыть запись в пятницу.", "В пятницу откроем запись."),
            ("Врачи собираются начать приём.", "Врачи начнут приём."),
            ("Мы намерены запустить сервис.", "Запустим сервис."),
            ("Мы планируем вернуть аванс.", "Аванс вернём."),
            ("Надеемся выплатить премию.", "Выплатим премию."),
            ("Планируем открыть офис. Откроем кафе.", "Откроем офис. Планируем открыть кафе."),
        ]:
            with self.subTest(a=a):
                self.risk(a,b,"intent")

    def test_delivery(self):
        for a,b in [
            ("В среду состоится передача заказа курьеру.", "В среду вы получите заказ."),
            ("Завтра отправим посылку.", "Завтра доставим посылку."),
            ("Мы отгрузим товар.", "Товар будет доставлен."),
            ("Передадим документы перевозчику.", "Вы получите документы от перевозчика."),
        ]:
            with self.subTest(a=a):
                self.risk(a,b,"delivery_stage")

    def test_requirements(self):
        for a,b in [
            ("Для участия нужны паспорт и билет.", "Для участия нужны паспорт или билет."),
            ("Нужно заполнить анкету и пройти интервью.", "Заполните анкету либо пройдите интервью."),
            ("Если есть опыт и портфолио, напишите.", "Если есть опыт или портфолио, напишите."),
            ("Нужны паспорт и билет. Нужны фото или анкета.",
             "Нужны паспорт или билет. Нужны фото и анкета."),
        ]:
            for x,y in [(a,b),(b,a)]:
                with self.subTest(x=x):
                    self.risk(x,y,"condition_logic")

    def test_exceptions(self):
        self.risk("Принимаем ежедневно, кроме среды.", "Принимаем ежедневно.", "exception_scope")
        self.risk("Вход всем, за исключением детей.", "Вход всем.", "exception_scope")
        self.risk("Для всех, кроме студентов.", "Для всех, кроме школьников.", "exception_scope", "review")

    def test_ambiguity(self):
        self.risk("Планируем написать письмо.", "Напишем письмо.", "intent", "review")
        self.risk("Планируем открыть запись.", "Откроем другой офис.", "intent", "review")
        self.risk("Планируем открыть запись.", "Возможно, откроем запись.", "intent", "review")
        self.risk("Планируем открыть запись.", "Не откроем запись.", "intent", "review")
        self.risk("Отправим заказ.", "Отправим заказ. Вы получите заказ.", "delivery_stage", "review")
        self.risk("Море и горы.", "Море или горы.", "condition_logic", "review")
        self.risk("Отправим заказ. Отправим заказ.", "Вы получите заказ.", "delivery_stage", "review")

    def test_equivalent_and_unrelated(self):
        for a,b in [
            ("Планируем открыть запись в пятницу.", "В пятницу планируем открыть запись."),
            ("Намерен открыть офис.", "Собираюсь открыть офис."),
            ("Планируем открыть запись.", "Планируем открыть запись. Откроем офис."),
            ("В пятницу передача заказа курьеру.", "В пятницу курьер получит заказ."),
            ("Отправим билет.", "Вы получите счёт."),
            ("Заказ отправим, посылку доставим.", "Посылку доставим, заказ отправим."),
            ("Передадим документы. Вы получите документы.", "Вы получите документы."),
            ("Нужно заполнить анкету и пройти интервью.", "Заполните анкету и пройдите интервью."),
            ("Нужен паспорт или билет.", "Нужен билет либо паспорт."),
            ("Примем всех, кроме детей.", "Примем всех, за исключением детей."),
            ("Кроме того, напишу.", "Напишу."),
            ("Вместе и навсегда.", "Вместе или навсегда."),
            ("Нужно принести паспорт. Или билет.", "Нужно принести паспорт и билет."),
            ("Ссылка https://example.org/планируем-открыть.", "Другая ссылка."),
            ("Привет!", "Привет!"),
        ]:
            with self.subTest(a=a):
                self.assertEqual(changes(a,b), [])

    def test_no_literal_output_and_no_context_override(self):
        a,b = "Планируем открыть Кедропарк.", "Откроем Кедропарк."
        for mode in ("rewrite","compare"):
            result = build(mode, before_doc=doc(a), after_doc=doc(b),
                           context_doc=doc(json.dumps([{"text": b, "source": "brief"}])))
            self.assertIn("intent", result["context_review"]["unresolved_blocker_kinds"])
            self.assertNotIn("кедропарк", json.dumps(result["fact_guard"],ensure_ascii=False).lower())
            self.assertEqual(result["decision"],"blocked" if mode=="rewrite" else "comparison_only")
            self.assertFalse(result["publication_ready"])

    def test_many_repeated_clauses(self):
        data = changes("Планируем открыть офис. "*500, "Откроем офис. "*500)
        self.assertEqual(len(data),1)
        self.assertEqual(data[0]["severity"],"review")
        self.assertEqual(data[0]["removed_count"],500)

    def test_schemas_and_core(self):
        path = "schemas/fact-guard.schema.json"
        self.assertEqual((SKILL/path).read_bytes(),(ROOT/path).read_bytes())
        guard = check("Можно.", "Можно.")
        self.assertEqual(json.loads((SKILL/path).read_text(encoding="utf-8"))["properties"]["guard_version"]["const"],
                         guard["guard_version"])
        self.assertEqual(guard["tool_version"],__version__)


if __name__ == "__main__":
    unittest.main()
