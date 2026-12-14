"""Independent examples of explicit relation changes and narrow equivalences."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"skills/slovodel"))
from slovodel_core.fact_guard import check
from slovodel_core import contrasts


class StatementTests(unittest.TestCase):
    def test_conflicts(self):
        for kind,a,b in [
            ("amount_binding","Север собрал 610 анкет. Запад собрал 300 анкет.",
             "Запад собрал 610 анкет, а Север — 300 анкет."),
            ("fee_inclusion","Укладка входит в тариф.","Укладка оплачивается отдельно."),
            ("condition_binding","До проверки идём в холл. После осмотра возвращаемся.",
             "До осмотра идём в холл. После проверки возвращаемся."),
            ("trade_direction","Куплю винтажные ботинки.","Продам винтажные ботинки."),
            ("outcome_role","Меня обыграл мастер из клуба.","Я выиграл у мастера из клуба."),
            ("comparison_sign","Перо легче, стоит дороже, чем блокнот.","Перо легче, стоит дешевле, чем блокнот."),
            ("response_status","Совет одобрил план.","Совет отклонил план."),
            ("stated_confidence","Возможно, трасса готова.","Трасса точно готова."),
        ]:
            with self.subTest(kind=kind):
                result=check(a,b)
                self.assertIn(kind,[x['kind'] for x in result["findings"]])
                self.assertFalse(result["publish_ready"])

    def test_ambiguity(self):
        for a,b in [
            ("Куплю сыр.","Продам торт."),
            ("Покупаем и продаём игрушки.","Продаём и покупаем игрушки."),
            ("Ласточки выше.","Ласточки ниже."),
            ("Первый корпус — 14. Второй корпус — 29.","Второй корпус — 29. Первый корпус — 14."),
            ("В пакет входит связь.","Связь входит в пакет."),
            ("Мы не оплачиваем отдельно.","Входит в договор."),
            ("Заказ оплачивается сейчас.","Я оплачу заказ завтра."),
        ]:
            self.assertFalse(list(contrasts._conflicts(a.lower(),b.lower())))
            self.assertFalse(list(contrasts._opposed(a.lower(),b.lower())))

    def test_conditional_review(self):
        for a,b,kind in [
            ("Неясно, связаны ли эти вещи.","Неясно, связано ли одно с другим.","number_word"),
            ("Половина этих студентов работает.","Работают 50 % из этих студентов.","quantity"),
            ("Читатели журнала платят 80 % обычной цены.","Читатели журнала получают скидку 20 %.","quantity"),
            ("В сумму входит выезд. Доставка оплачивается отдельно.",
             "В сумму включён выезд. Доставка в цену не входит.","polarity")
        ]:
            with self.subTest(a=a):
                flags=check(a,b)["findings"]
                self.assertIn(kind,[r['kind'] for r in flags if r['severity']=='review'])
        self.assertEqual(set(),contrasts.review_only("я"*8500,"",{},{}))

    def test_changed_price_or_reference_still_blocks(self):
        tests=[
            ("Читатели журнала платят 80 % обычной цены.","Читатели журнала получают скидку 80 %."),
            ("Читатели журнала платят 80 % обычной цены.","Читатели журнала получают скидку до 20 %."),
            ("Четверть выпускников работает.","Работают 25 % школьников."),
            ("В цену входит выезд. Доставка оплачивается отдельно.",
             "В цену включён выезд. Монтаж в цену не входит."),
            ("Потом забрали коробки.","Потом забрали одно кресло."),
        ]
        for a,b in tests:
            self.assertEqual("blocked",check(a,b)["decision"])
