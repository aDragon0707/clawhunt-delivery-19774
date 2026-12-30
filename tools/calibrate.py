"""Maintainer-only calibration. The scorer never imports this file."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
out = Path(sys.argv[1]).resolve()
out.mkdir(parents=True,exist_ok=False)
summary=[]


def run(name, source, cases=(), reject=None):
    args=[sys.executable,"-B","-X","utf8","verifier/check.py",str(source),*cases]
    print("START",name,flush=True)
    p=subprocess.run(args,cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                     encoding="utf8",timeout=600)
    lines=p.stdout.splitlines()
    evidence=[line for line in lines if line.startswith(("{","PASS ","QA_SEED=","R4 ","R7 ","AssertionError:"))]
    failures=[json.loads(line) for line in evidence if line.startswith("{") and not json.loads(line)["ok"]]
    if reject:
        valid=(p.returncode==1 and any(row["case"].startswith(reject) for row in failures))
    else:
        valid=p.returncode==0 and len([x for x in lines if x.startswith("PASS ")])==len(cases or range(12))
    if not valid:
        print(p.stdout[-1500:])
        raise SystemExit("unexpected result: "+name)
    (out/(name+".log")).write_text("\n".join(evidence)+"\n",encoding="utf8")
    row=dict(name=name,command="python -B -X utf8 verifier/check.py "+("workspace" if name in ["baseline","unchanged"] else name)+" "+" ".join(cases),
             exit=p.returncode,expected_failure=reject,assertions=sum(x.startswith("{") for x in evidence))
    summary.append(row)
    print("PASS",name,"exit",p.returncode,flush=True)


def replace_once(path,before,after):
    data=path.read_text("utf8")
    if data.count(before)!=1:
        raise ValueError(before)
    path.write_text(data.replace(before,after),encoding="utf8")


with tempfile.TemporaryDirectory() as d:
    temp=Path(d)
    run("baseline", "workspace", ["legacy","old_ui"])
    run("unchanged","workspace",reject="R1 POST")
    ui=Path(shutil.copytree(ROOT/"workspace",temp/"ui-only"))
    # Change just the release affordance while keeping the working v1 page.
    replace_once(ui/"index.html","release.disabled=lot.released;",
                 "release.disabled=lot.released || lot.samples.some(s=>s.reviews.some(r=>r.state==='pending'));")
    run("ui-only",ui,reject="R1 POST")
    fixed=Path(shutil.copytree(ROOT/"solution",temp/"sample-only"))
    replace_once(fixed/"rules.go","if !ready(l) {",'if l.ID == "AX-41" && !ready(l) {')
    run("sample-only",fixed,["gate","history"],"R3 POST")
    incomplete=Path(shutil.copytree(ROOT/"solution",temp/"no-notice"))
    replace_once(incomplete/"rules.go","r.Notice = trace",'r.Notice = ""')
    run("no-notice",incomplete,["orders"],"R2 effective")
    run("solution","solution")
    alternate=Path(shutil.copytree(ROOT/"solution",temp/"alternate"))
    shutil.copyfile(ROOT/"alternatives/rules.go",alternate/"rules.go")
    run("alternate",alternate)
(out/"results.json").write_text(json.dumps(summary,indent=2)+"\n",encoding="utf8")
print("OK calibration")
