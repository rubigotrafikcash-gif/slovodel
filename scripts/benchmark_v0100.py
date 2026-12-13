"""Replay the 0.10.0 synthetic blind challenge against a specified skill tree.

This is a fixed regression set after its first run, never a quality estimate
for real-world text. Only aggregate findings and case numbers are recorded.
"""
from pathlib import Path
import argparse
import hashlib
import json
import sys
import subprocess
from tempfile import TemporaryDirectory
from concurrent.futures import ThreadPoolExecutor
from collections import Counter

ROOT=Path(__file__).resolve().parents[1]
DIGESTS={
    "alpha": "6be7550d1569dcc27d088ca43c8e183af37397ad693de3138404212958e483a4",
    "beta": "5cc1eaf881e15f19229878fcb67eaf8ae1921e5ff304af96a6b4b4f49e59161e",
    "gamma": "0e563f4360c18e5167437ff694aef850c41122891f145991515935065c865d42",
    "delta": "47162e23af2169466cbd9e64c800cc7476ad3410ed87a111b69f17539101d88d"
}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skill",type=Path,default=ROOT/"skills/slovodel")
    parser.add_argument("--fixtures",type=Path,default=ROOT/"evals/v0100")
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--round",type=int,choices=(1,2),required=True)
    parser.add_argument("--jobs",type=int,choices=range(1,5),default=2)
    args=parser.parse_args()
    if args.output.exists():
        parser.error("output already exists")
    script=args.skill.resolve()/"scripts/check_workflow.py"
    cases=[]
    groups = ("alpha","beta") if args.round==1 else ("gamma","delta")
    for group in groups:
        digest=DIGESTS[group]
        raw=(args.fixtures/(group+".json")).read_bytes()
        if hashlib.sha256(raw.replace(b"\r\n",b"\n")).hexdigest()!=digest and hashlib.sha256(raw).hexdigest()!=digest:
            raise ValueError("fixture changed: "+group)
        data=json.loads(raw.decode("utf-8-sig"))
        if len(data)!=15:
            raise ValueError("fixture length")
        for i,(_,a,b,c) in enumerate(data,1):
            if len({a,b,c})!=3:
                raise ValueError("duplicate variants")
            cases.extend([(group+str(i),False,a,b),(group+str(i),True,a,c)])

    def run(case):
        key,changed,original,edit=case
        with TemporaryDirectory() as temp:
            path=Path(temp)
            before,after=original.encode(),edit.encode()
            (path/"original").write_bytes(before)
            (path/"draft").write_bytes(after)
            proc=subprocess.run([sys.executable,str(script),"--mode","rewrite",
                                 "--before","original","--after","draft","--output-dir","run",
                                 "--require-schema"],cwd=path,capture_output=True,timeout=120)
            def read(name):
                return json.loads((path/"run"/(name+".json")).read_bytes())
            e,v,c=read("execution"),read("verification"),read("core")
            hashes={"before":hashlib.sha256(before).hexdigest(),"after":hashlib.sha256(after).hexdigest()}
            if not (proc.returncode in (0,5) and proc.returncode==e["runner_exit_code"]==e["core_exit_code"]
                    and v["input_hashes"]==hashes and v["hash_checks"]==6
                    and v["schema_validation"]==v["structural_checks"]==e["verification"]=="passed"
                    and c["publication_ready"] is False
                    and v["tool_version"]==e["tool_version"]==c["tool_version"]
                    and hashlib.sha256((path/"run/core.json").read_bytes()).hexdigest()==v["report_sha256"]):
                raise ValueError("verification mismatch: "+key)
            flags=c["fact_guard"]["findings"]
            blocked=[f["kind"] for f in flags if f["severity"]=="blocker"]
            review=[f["kind"] for f in flags if f["severity"]=="review"]
            if bool(blocked)!=(proc.returncode==5):
                raise ValueError("decision mismatch: "+key)
            return dict(version=e["tool_version"],case=key,changed=changed,block=blocked,
                        review=review,signal="block" if blocked else "review" if review else "none")

    with ThreadPoolExecutor(args.jobs) as pool:
        results=list(pool.map(run,cases))
    if len({r["version"] for r in results})!=1:
        raise ValueError("mixed versions")
    summary={k:dict(Counter(r["signal"] for r in results if r["changed"]==v))
             for k,v in (("substitutions",True),("preserved",False))}
    with args.output.open("x",encoding="utf-8",newline="\n") as out:
        json.dump({"summary":summary,"results":results},out,ensure_ascii=False,indent=2)
        out.write("\n")
    print(results[0]["version"],summary)


if __name__=="__main__":
    main()
