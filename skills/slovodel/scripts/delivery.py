#!/usr/bin/env python3
"""Подготовить разметку для проверки голосом без сохранения исходных слов."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from slovodel_core.delivery import DEFAULT_BREATH_VOWELS, analyze, compare  # noqa: E402
from slovodel_core.io import DataError, emit_json, read_text  # noqa: E402


class Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse normally echoes paths and unknown option values.
        self.exit(2, "SLOVODEL_ERROR: INVALID_ARGUMENTS\n")


def execute(argv: list[str] | None = None) -> int:
    parser = Parser(
        prog="slovodel-delivery", allow_abbrev=False,
        description="Карта мест для чтения вслух. Один текст или пара версий в UTF-8.",
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--input", help="Один текст.")
    source.add_argument("--before", help="Первая версия при сравнении.")
    parser.add_argument("--after", help="Вторая версия, обязательна с --before.")
    parser.add_argument("--verse", action="store_true", help="Добавить строки и строфы.")
    parser.add_argument("--breath-vowels", type=int, default=DEFAULT_BREATH_VOWELS,
                        help="Отметить группы длиннее N гласных (по умолчанию %(default)s).")
    parser.add_argument("--output", help="Новый файл JSON, по умолчанию вывод в stdout.")
    opts = parser.parse_args(argv)
    if (opts.before is None) != (opts.after is None) or opts.breath_vowels < 1:
        parser.error("INVALID_ARGUMENTS")
    try:
        if opts.input is not None:
            result = analyze(read_text(opts.input)[1], verse=opts.verse,
                             breath_vowels=opts.breath_vowels)
        else:
            result = compare(read_text(opts.before)[1], read_text(opts.after)[1],
                             verse=opts.verse, breath_vowels=opts.breath_vowels)
        emit_json(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2),
                  opts.output)
        return 0
    except DataError as error:
        print("SLOVODEL_ERROR: " + str(error), file=sys.stderr)
        return 3 if str(error).startswith("INPUT_") else 4


if __name__ == "__main__":
    raise SystemExit(execute())
