"""Read a saved, voluntarily shared response. Offline. No automated grading."""
import argparse
import hashlib
import json
from pathlib import Path


def code(i,series):
    return hashlib.sha256(f"slovodel-field-1/{i}/{series}".encode()).hexdigest()[:16]


def lookup(i):
    return {code(i,k+"_"+j):k+"_"+j for k in ("plain","guide","full","candidate") for j in "ab"}


def parse(document,keys):
    if document["version"]!="slovodel-field-1":
        raise ValueError("VERSION")
    mode=document["mode"]
    maximum={"read":6,"pair":7,"own":1}[mode]
    if not 1<=len(document["answers"])<=maximum:
        raise ValueError("COUNT")
    if mode=="own":
        return document["answers"]
    seen=set()
    rows=[]
    for item in document["answers"]:
        i=item["number"]
        if type(i)!=int or not 1<=i<=120 or i in seen:
            raise ValueError("BAD_ID")
        seen.add(i)
        names=[lookup(i)[x] for x in item["items"]]
        if len(names)!=(1 if mode=="read" else 2):
            raise ValueError("BAD_LIST")
        row={"id":i,"series":names,"response":item}
        if mode=="read":
            row.update(reference=keys[i-1])
        else:
            row.update(identical_control=names[0]==names[1])
            if not item.get("skipped"):
                row["selection"]={"A":names[0],"B":names[1],"tie":"tie","reject":"reject"}[item["answer"]]
        rows.append(row)
    return rows


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("response",type=Path)
    opt=cli.parse_args()
    if not opt.response.is_file() or opt.response.stat().st_size>500000:
        cli.error("SIZE_OR_TYPE")
    data=json.loads(opt.response.read_bytes())
    keys=json.loads((Path(__file__).resolve().parents[1]/"evals/v1/reader-key.json").read_bytes())
    print(json.dumps(parse(data,keys),ensure_ascii=False,indent=2))
