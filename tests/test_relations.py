"""Editorial relations, false alarms, evidence integrity and both CLI paths."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/slovodel"
sys.path.insert(0, str(SKILL))
from slovodel_core import relations
from slovodel_core.fact_guard import check, stem
from slovodel_core.workflow import build
from slovodel_core.verification import VerificationError, verify


def doc(s):
    return s.encode(), s


class RelationshipTest(unittest.TestCase):
    def assert_kind(self, a, b, name, severity="blocker"):
        result = check(a, b)
        self.assertIn((name, severity), [(f["kind"],f["severity"]) for f in result["findings"]])
        self.assertFalse(result["publish_ready"])

    def test_role_changes(self):
        for a,b in (
            ("Заказчик платит исполнителю за правки.", "Исполнитель платит заказчику за правки."),
            ("Студия отправила клиенту анкету.", "Клиент отправил студии анкету."),
            ("Водитель передал курьеру конверт.", "Курьер передал водителю конверт."),
            ("Ты платишь мне.", "Я плачу тебе."),
        ):
            with self.subTest(a=a):
                self.assert_kind(a,b,"participant_role")

    def test_roles_with_free_word_order(self):
        a = "Заказчик платит исполнителю за правки."
        for b in ("За правки платит заказчик исполнителю.",
                  "Исполнителю за правки платит заказчик.", a,
                  "Заказчик платит типографии за правки."):
            self.assertNotIn("participant_role", [x["kind"] for x in check(a,b)["findings"]])
        self.assertFalse(relations.changes(a,a,stem))

    def test_two_predicates(self):
        a = "Редактор проверил перевод, автор проверил цифры."
        self.assert_kind(a, "Редактор проверил цифры, автор проверил перевод.",
                         "action_binding", "review")
        self.assertEqual(relations.changes(a,"Автор проверил цифры. Редактор проверил перевод.",stem),[])
        self.assert_kind("Мы передадим договор, а отдел проверит смету.",
                         "Мы проверим договор, а отдел передаст смету.", "action_binding", "review")

    def test_inclusion(self):
        self.assert_kind("В цену входят монтаж и доставка.",
                         "В цену входит монтаж. Доставка оплачивается отдельно.", "inclusion")
        self.assert_kind("В стоимость входит завтрак.", "Завтрак не входит в стоимость.", "inclusion")
        for a,b in [("Ужин включён в цену.", "В цену входит ужин. Обед оплачивается отдельно."),
                    ("В цену входят монтаж и доставка.", "Доставка и монтаж входят в цену."),
                    ("Вышел отдельно.", "Оплата завтра.")]:
            self.assertEqual(relations.changes(a,b,stem),[])

    def test_directions_and_time(self):
        self.assert_kind("Приходите после встречи.", "Приходите до встречи.", "time_order")
        a="В первой группе возвратов меньше, чем во второй."
        self.assert_kind(a,a.replace("меньше","больше"),"direction")
        self.assertEqual(relations.changes(a,"Во второй группе возвратов больше, чем в первой.",stem),[])
        self.assertEqual(relations.changes("Тариф выше.", "Расход ниже.",stem),[])
        self.assertEqual(relations.changes("Не меньше трёх.", "Не больше трёх.",stem),[])

    def test_conditions_and_strength(self):
        for a,b,key in (
            ("Ориентировочно ответим в понедельник.","В понедельник ответим.","certainty"),
            ("После ремонта очередь выросла.","Из-за ремонта очередь выросла.","cause"),
            ("Если согласуют, примем заказ.","Примем заказ.","requirement"),
            ("Позвоню только участникам.","Позвоню всем.","scope_limit"),
        ):
            self.assert_kind(a,b,key,"review")
        self.assert_kind("Для записи достаточно звонка или письма.",
                         "Для записи нужны и звонок, и письмо.", "condition_logic")
        self.assert_kind("Планируем пригласить финалистов.","Пригласим финалистов.","intent")

    def test_stages(self):
        self.assert_kind("Письмо готово к отправке.", "Письмо отправим.", "readiness")
        self.assert_kind("В среду заказ будет готов к отправке.", "Заказ отправим в среду.", "readiness")
        self.assert_kind("Отправим ссылку на почту.", "Вы получите ссылку на почту.", "delivery_stage")
        self.assertFalse(relations.changes("Заказ готов к отправке.", "Письмо отправим.",stem))
        self.assertFalse(relations.changes("Завтра отправим заказ.", "Отправим заказ завтра.",stem))

    def test_amount_role_and_unit(self):
        a="Я плачу 50 000 рублей в месяц."
        self.assertNotEqual(check(a,"В месяц я плачу 50 000 рублей.")["decision"],"blocked")
        self.assert_kind(a,"В неделю я плачу 50 000 рублей.","commercial_term")
        self.assert_kind("За час плачу 700 рублей. За день плачу 4000 рублей.",
                         "За день плачу 700 рублей. За час плачу 4000 рублей.", "commercial_term")
        a="Оклад 40 000 рублей, после испытания — до 60 000."
        b="Оклад 40 000 рублей. После испытания — до 60 000 рублей."
        self.assert_kind(a,b,"money","review")
        self.assert_kind(a,b.replace("60 000","65 000"),"money")
        self.assert_kind(a,b.replace("до","от"),"commercial_term")
        self.assert_kind("В группе до 4000.", "В группе до 4000 рублей.", "money")

    def test_evidence_keeps_identity_private(self):
        a="Стажёр передал мастеру рукопись."
        b="Мастер передал стажёру рукопись."
        data = build("rewrite",before_doc=doc(a), after_doc=doc(b),
                     context_doc=doc(json.dumps([{"text":b,"source":"author"}])))
        self.assertIn("participant_role",data["context_review"]["unresolved_blocker_kinds"])
        self.assertEqual(data["decision"],"blocked")
        self.assertNotIn("мастер",json.dumps(data,ensure_ascii=False).lower())

    def test_no_contact_text_or_repeated_warning(self):
        self.assertFalse(relations.changes("Сайт https://example.org/если.", "Сайт обновлён.", stem))
        result = relations.changes("После курса заказы выросли. "*300,
                                   "Благодаря курсу заказы выросли. "*300, stem)
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]["added_count"],300)


    def test_cross_clause_review(self):
        for a,b,kind in (
            ("Оператор отправил заявку менеджеру. Тот передал её инженеру.",
             "Оператор отправил заявку менеджеру. Оператор передал заявку инженеру.","participant_role"),
            ("Мужчина передал ребёнку карту. Женщине он передал ключи.",
             "Мужчина передал ключи ребёнку, а карту — женщине.","action_binding"),
            ("Тур стоит 700 рублей за группу.", "Тур стоит 700 рублей с человека.", "billing_unit"),
            ("Берём кандидатов с результатом свыше 90 баллов.",
             "Берём кандидатов с результатом не менее 90 баллов.", "threshold"),
            ("Взнос 500 рублей. Из них 30 рублей за помощь.",
             "Взнос 500 рублей плюс 30 рублей за помощь.", "inclusion"),
            ("Из-за грозы закрыли причал.", "Причал закрыли из-за ремонта.", "cause"),
            ("Инженер проверяет только чертежи. Заказчик смотрит фотографии.",
             "Инженер проверяет только фотографии. Заказчик смотрит чертежи.", "scope_limit"),
            ("Подойдут письмо либо звонок. Одного из них хватит.",
             "Достаточно письма или звонка.", "number_word"),
        ):
            with self.subTest(a=a):
                self.assert_kind(a,b,kind,"review")

    def test_controls_and_long_text(self):
        for a,b,kind in (
            ("Задание выполнила Анна Иванова.", "Работа Анны Ивановой.", "person"),
            ("Курс — 900 рублей за группу.", "Стоимость курса — 900 рублей с группы.", "billing_unit"),
            ("Приходите до 18 часов.", "Приходите не более чем на 18 часов.", "threshold"),
            ("Порог выше 3.", "Новый порог выше 3.", "direction"),
            ("Результат свыше 70 баллов.", "Результат больше 70 баллов.", "threshold"),
        ):
            self.assertNotIn(kind,[x["kind"] for x in check(a,b)["findings"]])
        prefix="Пример текста. "*2400
        self.assert_kind(prefix+"Менеджер передал водителю письмо.",
                         prefix+"Водитель передал менеджеру письмо.","participant_role")
        self.assert_kind("Врач ответил Анне Ивановой.", "Врач ответил Анне Петровой.","person")


class BriefTest(unittest.TestCase):
    def setUp(self):
        self.brief = doc("Пункт примет заказ за 900 рублей.")
        self.draft = doc("Пункт примет заказ за 1000 рублей.")
        self.inputs = {"brief":self.brief[0],"input":self.draft[0]}
        self.report = build("create", brief_doc=self.brief, input_doc=self.draft)

    def test_aggregate_report(self):
        result = verify(self.report, self.inputs, core_exit_code=5, schema_dir=SKILL/"schemas")
        self.assertEqual(result["hash_checks"],3)
        self.assertEqual(self.report["decision"],"blocked")
        self.assertIn("screen_brief_facts",self.report["steps_executed"])
        self.assertNotIn("Пункт",json.dumps(self.report,ensure_ascii=False))
        self.assertEqual(self.report["fact_guard"]["source_sha256"],hashlib.sha256(self.brief[0]).hexdigest())
        self.assertFalse(self.report["publication_ready"])
        valid=build("create",brief_doc=self.brief,input_doc=self.brief)
        verify(valid,{"brief":self.brief[0],"input":self.brief[0]},core_exit_code=0,schema_dir=SKILL/"schemas")
        self.assertEqual(valid["decision"],"draft_requires_review")

    def test_verify_fails_closed(self):
        for tamper in ("hash","remove","brief","guard","decision","evidence"):
            with self.subTest(tamper=tamper), self.assertRaises(VerificationError):
                r=deepcopy(self.report)
                docs=self.inputs.copy()
                if tamper=="hash":docs["brief"]=b"another document"
                if tamper=="remove":del docs["brief"]
                if tamper=="brief":r["fact_guard"]=None
                if tamper=="guard":r["fact_guard"]["decision"]="review_required"
                if tamper=="decision":r["decision"]="draft_requires_review"
                if tamper=="evidence":r["fact_guard"]["findings"]=[]
                verify(r,docs,core_exit_code=0 if tamper=="decision" else 5,schema_dir=SKILL/"schemas")

    def test_invalid_source(self):
        for mode,brief in (("compare",self.brief),("audit",self.brief),("create",doc("  "))):
            with self.assertRaises(ValueError):
                build(mode,brief_doc=brief,input_doc=self.draft)

    def test_advisory_only(self):
        r=build("create",brief_doc=doc("После урока выросли оценки."),
                input_doc=doc("Благодаря уроку выросли оценки."))
        self.assertIn("FACT_GUARD_REVIEW_ITEMS",r["warnings"])
        self.assertEqual(r["decision"],"draft_requires_review")

    def test_cli_and_detached_verifier(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for k,v in self.inputs.items():
                (root/k).write_bytes(v)
            def run(cli,*args):
                return subprocess.run([sys.executable,str(SKILL/"scripts"/cli),*args],cwd=d,
                                      capture_output=True,timeout=45).returncode
            argv=["--input","input","--brief","brief"]
            self.assertEqual(run("workflow.py","--mode","audit",*argv),2)
            self.assertEqual(run("check_workflow.py","--mode","create",*argv,"--output-dir","run"),5)
            verify_args=["--report","run/core.json","--core-exit-code","5"]
            self.assertEqual(run("verify_workflow.py",*argv,*verify_args),0)
            self.assertEqual(run("verify_workflow.py","--input","input",*verify_args),6)


if __name__=="__main__":
    unittest.main()
