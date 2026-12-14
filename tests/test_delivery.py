"""Автономные проверки карты чтения и двух опубликованных арифметических примеров."""
from decimal import Decimal, ROUND_HALF_UP, localcontext
from fractions import Fraction
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "slovodel"
SCRIPT = SKILL / "scripts" / "delivery.py"
sys.path.insert(0, str(SKILL))

from slovodel_core import delivery as d
from slovodel_core.metrics import calculate
from slovodel_core.zhuravlev import PUBLISHED_VECTORS, weighted_score


class DeliveryTests(unittest.TestCase):
    def test_explicit_slash_overrides_punctuation_no_empty_groups(self):
        report = d.analyze("— Слышите?.. / Да, слышу! // Идём — пора.\r\n\r\nтеперь")
        self.assertEqual(
            [(g["line"], g["group"], g["end"]) for g in report["groups"]],
            [(1, 1, "manual"), (1, 2, "punctuation"), (1, 3, "manual"),
             (1, 4, "punctuation"), (1, 5, "sentence"), (3, 1, "line")],
        )
        self.assertEqual(report["mode"], "speech")
        self.assertNotIn("verse_lines", report)
        self.assertNotIn("lexical_comparison", report)

    def test_abbreviations_and_initials(self):
        data = d.analyze("г. Омск, ул. Пушкина. А. С. Пушкин и т. д. Ещё строка")
        self.assertEqual([x["words"] for x in data["groups"]], [2, 2, 6, 2])

    def test_numbers_are_review_positions_not_vowels_or_breaks(self):
        data = d.analyze("С 09:30 до 11.45 / 12.06.2026, 1/2 и 4–6. Стоит 2\u202f500,50 ₽.")
        groups = data["groups"]
        self.assertEqual([g["digits"] for g in groups], [[2, 4], [1], [1, 3], [2]])
        self.assertEqual([g["vowels"] for g in groups], [1, 0, 1, 2])
        self.assertEqual(data["totals"]["words"], 4)
        self.assertEqual(groups[0]["end"], "manual")

    def test_written_numbers_marked_conservatively(self):
        group = d.analyze("Одна и две из трёх или четырех")["groups"][0]
        self.assertEqual(group["numerals"], [1, 3, 5, 7])
        self.assertEqual(group["yo"], [[5, 1]])

    def test_acute_and_yo_are_distinct_positions_after_nfc(self):
        a = d.analyze("Ёж идёт к замку за́мок замо́к мука муки́ всё все")
        b = d.analyze("Е\u0308ж иде\u0308т к замку за́мок замо́к мука муки́ всё все")
        self.assertEqual(a, b)
        group = a["groups"][0]
        self.assertEqual(group["acute"], [[5, 1], [6, 2], [8, 2]])
        self.assertEqual(group["yo"], [[1, 1], [2, 2], [9, 1]])
        self.assertEqual(group["homographs"], [4, 7, 10])
        self.assertNotIn("check_marks", group)

    def test_bad_marks_are_not_auto_corrected(self):
        group = d.analyze("ма́ма́ с́нег ё́ж бе́рёза за́́мок")["groups"][0]
        self.assertEqual(group["check_marks"], [1, 2, 4, 5])
        self.assertEqual(group["yo"], [[3, 1], [4, 2]])
        self.assertNotIn([2, 1], group["acute"])

    def test_repeated_words_and_join_positions(self):
        groups = d.analyze("Там и та́м спит тень. Там дремлет тень.\n\nТам тень.")["groups"]
        self.assertEqual(groups[0]["near_repeat"], [[1, 3]])
        self.assertIn([4, 5], groups[0]["junction"])
        self.assertTrue(groups[1]["same_start"])
        self.assertTrue(groups[1]["same_end"])
        self.assertNotIn("same_start", groups[2])
        self.assertNotIn("same_end", groups[2])
        self.assertNotIn("junction", d.analyze("спит 8 туч")["groups"][0])
        self.assertIn([1, 2], d.analyze("текст сплошной")["groups"][0]["junction"])

    def test_breath_threshold_is_explicit_and_strict(self):
        data = d.analyze("Моя весна. Моя весна пришла.", breath_vowels=4)
        self.assertEqual([g["breath_review"] for g in data["groups"]], [False, True])
        self.assertEqual(data["totals"]["breath_review"], 1)
        self.assertEqual(data["breath_review_above_vowels"], 4)
        for value in (False, 0, -1, 3.2):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "INVALID_BREATH"):
                d.analyze("Текст", breath_vowels=value)

    def test_verse_tracks_lines_even_when_lowercase_or_split_by_punctuation(self):
        text = "\r\nНочь, тиха́ вода́\nночь, и спит вода́.\n \nночь, поёт вода́"
        report = d.analyze(text, verse=True)
        lines = report["verse_lines"]
        self.assertEqual(report["mode"], "verse")
        self.assertEqual([(x["line"], x["stanza"]) for x in lines], [(2, 1), (3, 1), (5, 2)])
        self.assertEqual([x["vowels"] for x in lines], [5, 5, 5])
        self.assertEqual(lines[0]["acute"], [3, 5])
        self.assertEqual(lines[0]["end"], "line")
        self.assertEqual(lines[1]["end"], "sentence")
        self.assertTrue(lines[1]["same_start"] and lines[1]["same_end"])
        self.assertEqual(lines[2]["yo"], [3])
        self.assertNotIn("same_start", lines[2])
        self.assertNotIn("same_end", lines[2])
        self.assertEqual(sum(x["vowels"] for x in lines), report["totals"]["vowels"])

    def test_uses_shared_word_and_vowel_rules(self):
        text = ("Розово‑синий д’Артаньян. Лёд и лед. taiga тeкст ве\u00adтер. "
                "Mail test@example.org https://example.org/42")
        reference = {m["id"]: m["value"] for m in calculate(text)}
        report = d.analyze(text)
        total = report["totals"]
        self.assertEqual(total["words"], reference["token_count"])
        self.assertEqual(total["russian_words"], reference["russian_token_count"])
        self.assertEqual(total["vowels"], reference["russian_orthographic_syllable_total"])
        self.assertTrue(any("other_script" in g for g in report["groups"]))
        self.assertFalse(any("digits" in g for g in report["groups"]))

    def test_no_text_personal_data_or_fabricated_audio(self):
        text = "Сверхтайна Сверхтайна у Почтарёва 71285926. name@mail.example"
        report = d.compare(text, text, verse=True)
        self.assertEqual(report["before"], report["after"])
        encoded = json.dumps(report, ensure_ascii=False).casefold()
        for value in ("сверхтайна", "почтарёва", "71285926", "mail.example",
                      '"transcription"', '"duration"', '"speech_rate"', '"score"'):
            self.assertNotIn(value, encoded)
        self.assertIn("NO_AUDIO_OR_DURATION_MEASURED", report["warnings"])

    def test_empty_and_punctuation_only(self):
        for text in ("", " — /// .. !! \n\n", "https://example.test/1"):
            with self.subTest(text=text):
                data = d.analyze(text, verse=True)
                self.assertEqual(data["groups"], [])
                self.assertEqual(data["verse_lines"], [])
                self.assertEqual(data["totals"]["vowels"], 0)

    def test_limits_do_not_truncate_totals_or_lexical_calculation(self):
        first = "я\n" * (d.MAX_GROUPS + 2)
        second = "я\n" * (d.MAX_GROUPS + 1) + "ты\n"
        data = d.compare(first, second, verse=True)
        self.assertEqual(data["before"]["omitted_groups"], 2)
        self.assertEqual(data["after"]["omitted_lines"], 2)
        self.assertEqual(data["before"]["totals"]["words"], d.MAX_GROUPS + 2)
        self.assertEqual(data["lexical_comparison"]["before"]["iteration"], d.MAX_GROUPS + 2)
        self.assertEqual(data["lexical_comparison"]["after"]["iteration"], (d.MAX_GROUPS + 2) / 2)
        many = d.analyze("ёж " * (d.MAX_POSITIONS + 1), verse=True)
        for record in (many["groups"][0], many["verse_lines"][0]):
            self.assertTrue(record["positions_limited"])
            self.assertEqual(len(record["yo"]), d.MAX_POSITIONS)
            self.assertEqual(record["vowels"], d.MAX_POSITIONS + 1)


class LexicalTests(unittest.TestCase):
    def test_iteration_and_repeat_share_no_duplicate_hapax_index(self):
        pair = d.compare("вода вода́ чай снег", "вода сок чай снег")["lexical_comparison"]
        self.assertEqual(pair["status"], "reproducible")
        self.assertEqual(pair["before"], {"iteration": 1.333333, "repeated_token_pct": 50})
        self.assertEqual(pair["after"], {"iteration": 1, "repeated_token_pct": 0})

    def test_independent_descriptions_and_yo_is_not_e(self):
        pair = d.compare("лёд лёд лёд лед", "лёд лёд лед лед")["lexical_comparison"]
        self.assertEqual(pair["before"], {"iteration": 2, "repeated_token_pct": 75})
        self.assertEqual(pair["after"], {"iteration": 2, "repeated_token_pct": 100})

    def test_never_compares_mismatched_or_empty_windows(self):
        for a, b, reason in [
            ("Вода", "Чай и вода", "UNEQUAL_WORD_COUNTS"),
            ("Море", "Море sea", "UNEQUAL_WORD_COUNTS"),
            ("Море sea", "Море синее", "UNEQUAL_WORD_COUNTS"),
            ("123", "123", "NO_RUSSIAN_WORDS"),
            ("", "Русский", "NO_RUSSIAN_WORDS"),
            ("Text", "Book", "NO_RUSSIAN_WORDS"),
        ]:
            with self.subTest(a=a, b=b):
                pair = d.compare(a, b)["lexical_comparison"]
                self.assertEqual(pair["status"], "unavailable")
                self.assertEqual(pair["reason"], reason)
                self.assertIsNone(pair["before"])
                self.assertIsNone(pair["after"])


class PublishedArithmeticTests(unittest.TestCase):
    def test_two_original_frequency_examples_one_rounding_rule(self):
        # А. П. Журавлёв, «Звук и смысл», с. 32–33. Only two worked examples.
        # Input frequencies in thousandths. No rounded intermediate weights.
        scores = {v["id"]: v["input"]["scores"] for v in PUBLISHED_VECTORS
                  if v["kind"] == "simple_mean"}
        for label, per_mille, stressed, exact, rounded, printed in [
            ("lik", [17, 15, 30], 1, Fraction(2109, 1025), "2.1", "2.0"),
            ("khrap", [8, 24, 46, 20], 2, Fraction(13309, 3506), "3.8", "3.8"),
        ]:
            with self.subTest(label=label), localcontext() as ctx:
                ctx.prec = 40
                elements = [
                    {"score": score, "frequency": p / 1000,
                     "first": i == 0, "stressed": i == stressed}
                    for i, (score, p) in enumerate(zip(scores["zh-" + label + "-simple"],
                                                        per_mille, strict=True))
                ]
                result = weighted_score(elements)
                self.assertEqual(result["value"], round(float(exact), 6))
                # Independent rational calculation avoids rounding twice.
                weights = [Fraction((4 if i == 0 else 1) * (2 if i == stressed else 1), p)
                           for i, p in enumerate(per_mille)]
                ratio = sum(w * Fraction(str(e["score"]))
                            for w, e in zip(weights, elements, strict=True)) / sum(weights)
                self.assertEqual(ratio, exact)
                value = Decimal(ratio.numerator) / Decimal(ratio.denominator)
                tenth = value.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
                self.assertEqual(tenth, Decimal(rounded))
                self.assertEqual(tenth == Decimal(printed), label == "khrap")


class DeliveryCliTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.source = self.home / "скрытый-путь.txt"
        self.source.write_text("Ещё одна строка", encoding="utf-8-sig")

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-X", "utf8", str(SCRIPT), *map(str, args)],
            cwd=self.home, capture_output=True, timeout=20,
        )

    def test_stdout_in_isolated_python_without_packages(self):
        proc = self.cli("--input", self.source, "--verse", "--breath-vowels", "1")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, b"")
        self.assertEqual(json.loads(proc.stdout), d.analyze("Ещё одна строка", verse=True, breath_vowels=1))
        self.assertNotIn(self.source.name.encode(), proc.stdout)

    def test_output_is_exclusive_including_input_path(self):
        target = self.home / "result.json"
        pair = self.cli("--before", self.source, "--after", self.source, "--output", target)
        self.assertEqual(pair.returncode, 0, pair.stderr)
        self.assertEqual(pair.stdout, b"")
        self.assertEqual(json.loads(target.read_bytes())["lexical_comparison"]["status"], "reproducible")
        for path in (target, self.source):
            original = path.read_bytes()
            result = self.cli("--input", self.source, "--output", path)
            self.assertEqual(result.returncode, 4)
            self.assertEqual(path.read_bytes(), original)
            self.assertNotIn(path.name.encode(), result.stderr)

    def test_input_and_argument_errors_are_private(self):
        self.source.write_bytes(b"\xff")
        for code, args in [
            (3, ["--input", self.source]),
            (3, ["--input", self.home / "missing"]),
            (2, ["--input", self.source, "--after", self.source]),
            (2, ["--before", self.source]),
            (2, ["--input", self.source, "--breath-vowels", "0"]),
            (2, ["--input", self.source, "--breath-vowels", "SomePrivateString"]),
        ]:
            with self.subTest(code=code, args=args):
                proc = self.cli(*args)
                self.assertEqual(proc.returncode, code)
                self.assertEqual(proc.stdout, b"")
                self.assertNotIn(self.source.name.encode(), proc.stderr)
                self.assertNotIn(b"missing", proc.stderr)
                self.assertNotIn(b"SomePrivateString", proc.stderr)
                self.assertNotIn(b"Traceback", proc.stderr)


if __name__ == "__main__":
    unittest.main()
