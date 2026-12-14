"""Positive and hard negative comparisons, without any evaluation keys."""
from pathlib import Path
import sys
import unittest

SKILL = Path(__file__).resolve().parents[1]/"skills/slovodel"
sys.path.insert(0,str(SKILL))
from slovodel_core import contrasts
from slovodel_core.fact_guard import check


class ContrastTests(unittest.TestCase):
    def test_short_changes(self):
        for kind,before,after in [
            ("reading","Это а́тлас.","Это атла́с."),
            ("reading","Всё пропало.","Все пропали."),
            ("negation_scope","Писать нельзя, звонить.","Писать, нельзя звонить."),
            ("negation_scope","Не все ответили.","Никто не ответил."),
            ("case_role","Оператор позвал журналиста.","Журналист позвал оператора."),
            ("case_role","Письмо бухгалтеру. Стажёра в копию.","Письмо стажёру. Бухгалтера в копию."),
            ("boundary","Группа с 12 лет.","Группа для тех, кто старше 12 лет."),
            ("term_binding","В пятницу физика. В субботу химия.","В пятницу химия. В субботу физика."),
            ("term_binding","Север — 200 ₽. Юграл — 300 ₽.","Юграл — 200 ₽. Север — 300 ₽."),
            ("term_binding","Оля сдала отчёт, Инна приняла копии.","Инна сдала отчёт, Оля приняла копии."),
            ("unit_scope","За пару — 800 ₽.","За каждый — 800 ₽."),
            ("commitment","Я хотел отправить бланк.","Я обещал отправить бланк."),
            ("evidence_type","По оценке мастера, это долго.","По данным мастера, это долго."),
            ("time_origin","Через год после выпуска.","Через год со дня покупки."),
            ("ratio_base","Доля упала на 8 п.п.","Доля упала на 8 %."),
            ("ratio_base","Из тех, кто записался, 5% пришли.","Записались 5% пришедших."),
            ("causal_link","Экран погас из-за перегрева.","Экран погас, из-за чего перегрев усилился."),
            ("quoted_text","Написал «извини».","Написал «прости»."),
        ]:
            with self.subTest(kind=kind,before=before):
                self.assertIn(kind,[x["kind"] for x in check(before,after)["findings"]])
                signals={x['kind']:x['severity'] for x in contrasts.findings(before,after)}
                self.assertEqual('review',signals[kind])
                if before.startswith('Север —'):
                    self.assertEqual('blocker',signals['amount_binding'])
                else:
                    self.assertTrue(all(value=='review' for value in signals.values()))

    def test_no_new_signal(self):
        for a,b in [
            ("Заметка «Сад».","«Сад» — заметка."),
            ("Бро́сить нельзя, хранить.","Бро́сить нельзя. Хранить."),
            ("С 10 лет включительно.","Всем, кому исполнилось 10 лет."),
            ("С 10 до 19.","В группе старше 10 лет."),
            ("Треть участников пришла.","Пришла треть участников."),
            ("В пятницу Мила, в среду Глеб.","В среду Глеб, в пятницу Мила."),
            ("Идти нельзя, ждать.","Идти нельзя, ждать."),
            ("Всё"*3000,"Все"*3000),
        ]:
            self.assertEqual([],contrasts.findings(a,b))

    def test_identical_clock(self):
        a="До 15:00 принимает дежурный оператор. С 15:00 принимает руководитель."
        b="С 15:00 звоните руководителю, а до этого времени оператору."
        self.assertTrue(contrasts.repeated_clock(a,b))
        self.assertFalse(contrasts.repeated_clock(a,"С 15:00 звоните оператору, а до этого времени руководителю."))
        self.assertFalse(contrasts.repeated_clock(a,b+" 5"))
        self.assertFalse(contrasts.repeated_clock(a,"С 16:00 ждём вас."))
        self.assertFalse(contrasts.repeated_clock(a*500,b))
        self.assertEqual("blocked",check(a,b,("15:00",))["decision"])

    def test_repeated_name(self):
        a="Отчёты проверяет Георгий. Во время его отпуска их проверяет Антон."
        b="Отчёты проверяет Георгий. Во время отпуска Георгия их проверяет Антон."
        self.assertFalse([x for x in check(a,b)["findings"] if x['kind']=='proper_name' and x['severity']=='blocker'])
        self.assertEqual("blocked",check(a,b.replace("Георгия","Игоря"))['decision'])
