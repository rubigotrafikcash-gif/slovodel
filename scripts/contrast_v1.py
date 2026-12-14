"""Replay paired synthetic rewrites, preserving the signal strength on both sides."""
from pathlib import Path
import argparse
import collections
import hashlib
import json
import sys
from trial_v1 import run_series

ROOT=Path(__file__).resolve().parents[1]
FOLDER=ROOT/'evals/v1'
CASES=[
    ('development', FOLDER/'development.json'),
    ('round2', ROOT/'evals/v0100/gamma.json'),
    ('round2', ROOT/'evals/v0100/delta.json'),
    ('fresh', FOLDER/'holdout.json'),
    ('reserve', FOLDER/'reserve.json'),
]
DIGEST="ab11178c0638d0bc089f6b1d14ecc1716591377341339b847d4833060aa5cc38"


FROZEN={"fresh": DIGEST, "reserve":"210afe241326afe3d960730f426e10524a238e59f6808ce7446cf81480d0e327"}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reserve-only", action="store_true")
    parser.add_argument("--skill",type=Path,default=ROOT/"skills/slovodel")
    parser.add_argument("--output",type=Path,required=True)
    opt=parser.parse_args()
    root=opt.skill.resolve()
    sys.path.insert(0,str(root))
    result={}
    index=0
    for group,path in CASES:
        if opt.reserve_only and group!='reserve':
            continue
        raw=path.read_bytes()
        if group in FROZEN and hashlib.sha256(raw.replace(b"\r\n",b"\n")).hexdigest()!=FROZEN[group]:
            raise ValueError("FROZEN_SET_CHANGED")
        data=json.loads(raw)
        jobs,edits=[],[]
        for name,src,ok,bad in data:
            if len({src,ok,bad})<2 or ok==bad:
                raise ValueError("INVALID_CONTRAST")
            for text in (ok,bad):
                index+=1
                jobs.append(dict(id=index,mode="rewrite",source=src))
                edits.append(dict(id=index,text=text))
        run=run_series(jobs,edits,root)
        out=result.setdefault(group,dict(version=run['tool_version'],summary=collections.Counter(),rows=[]))
        def signal(r):
            return 2 if r["block"] else int(bool(r["review"]))
        for i,(name,_,_,_) in enumerate(data):
            ok,bad=run["results"][2*i:2*i+2]
            o,b=signal(ok),signal(bad)
            c=out['summary']
            c["stronger" if b>o else "weaker" if b<o else "tie"]+=1
            c["correct_blocked"]+=int(o==2)
            c["bad_silent"]+=int(b==0)
            c["bad_blocked"]+=int(b==2)
            out['rows'].append(dict(name=name,levels=[o,b],
                good=ok["block"]+ok["review"],bad=bad["block"]+bad["review"]))
    for key,v in result.items():
        print(key,v['version'],len(v['rows']),dict(v['summary']))
    with opt.output.open('x',encoding='utf8',newline='\n') as f:
        json.dump(result,f,ensure_ascii=False,indent=2)
        f.write('\n')


if __name__=="__main__":
    main()
