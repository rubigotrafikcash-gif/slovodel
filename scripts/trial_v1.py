"""Offline batch verification. No text is sent or copied into the report.

One process per skill release. A list of {id,text} is always the editor's
output, never a set of answer keys. All measurements are diagnostic.
"""
from pathlib import Path
import argparse
import hashlib
import json
import sys
from collections import Counter


def digest(b):
    return hashlib.sha256(b).hexdigest()


def read(p):
    data = json.loads(p.read_bytes().decode("utf-8-sig"))
    if not isinstance(data, list) or not data:
        raise ValueError("LIST_REQUIRED")
    return data


def indexed(rows):
    if any(type(r.get("id")) is not int or r["id"] < 1 for r in rows):
        raise ValueError("BAD_ID")
    if len({r["id"] for r in rows}) != len(rows):
        raise ValueError("REPEATED_ID")
    return {r['id']: r for r in rows}


def run_series(prompts, answers, root):
    from slovodel_core import __version__
    from slovodel_core.workflow import build
    from slovodel_core.verification import verify
    from slovodel_core.checked_workflow import word_count
    def doc(t):
        if not isinstance(t, str) or not t.strip() or len(t) > 100000:
            raise ValueError("BAD_TEXT")
        return t.encode(), t
    index = indexed(prompts)
    if set(indexed(answers)) - set(index):
        raise ValueError("UNKNOWN_ID")
    rows = []
    for row in answers:
        i = row['id']
        job = index[i]
        mode = job["mode"]
        if mode not in {"rewrite","create"}:
            raise ValueError("BAD_MODE")
        text = row["text"]
        a,b = doc(job["source"]), doc(text)
        if mode == "rewrite":
            kw = dict(before_doc=a, after_doc=b)
            inputs = {"before":a[0], "after":b[0]}
        else:
            kw = dict(brief_doc=a, input_doc=b)
            inputs = {"brief":a[0], "input":b[0]}
        report = build(mode, **kw)
        status = 5 if report["decision"] == "blocked" else 0
        check = verify(report, inputs, core_exit_code=status,
                       schema_dir=root/"schemas", require_schema=True)
        if (check["schema_validation"]!="passed" or check["structural_checks"]!="passed"
                or check["input_hashes"]!={k:digest(x) for k,x in inputs.items()}
                or report["publication_ready"] is not False):
            raise ValueError("EVIDENCE_MISMATCH")
        flags = report["fact_guard"]["findings"]
        bound = job.get("max_words")
        count = word_count(text)
        rows.append(dict(id=i, mode=mode, source_sha256=digest(a[0]), text_sha256=digest(b[0]),
                         decision=report['decision'], words=count, limit=bound,
                         too_long=bound is not None and count>bound,
                         block=sorted(set(f['kind'] for f in flags if f['severity']=='blocker')),
                         review=sorted(set(f['kind'] for f in flags if f['severity']=='review'))))
    return dict(tool_version=__version__, schema="passed", publication_ready=False, results=rows)


def main():
    q=argparse.ArgumentParser(description=__doc__)
    q.add_argument("--prompts",type=Path,required=True)
    q.add_argument("--answers",type=Path,required=True)
    q.add_argument("--skill",type=Path,default=Path(__file__).resolve().parents[1]/"skills/slovodel")
    q.add_argument("--output",type=Path,required=True)
    q.add_argument("--complete",action="store_true")
    args=q.parse_args()
    sys.path.insert(0,str(args.skill.resolve()))
    prompts=read(args.prompts)
    answers=read(args.answers)
    if args.complete and len(answers)!=len(prompts):
        q.error("INCOMPLETE_SERIES")
    report=run_series(prompts, answers, args.skill)
    report.update(prompts_sha256=digest(args.prompts.read_bytes()),answers_sha256=digest(args.answers.read_bytes()))
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(report,out,ensure_ascii=False,indent=2)
    print(report["tool_version"],len(answers),Counter(x["decision"] for x in report['results']))
    for x in report['results']:
        if x["block"] or x["review"] or x["too_long"]:
            print(x['id'], 'limit' if x['too_long'] else '-', ','.join(x['block']) or '-', ','.join(x['review']) or '-')


if __name__=="__main__":
    main()
