import json
import sys
import tempfile
import random
import os

seed_value = int(os.environ.get("QA_SEED", random.SystemRandom().getrandbits(48)))
rng = random.Random(seed_value)


def fresh_id(n):
    return rng.randbytes(n).hex()

from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from runtime import Session, ROOT, reset


def eq(label, actual, want):
    print(json.dumps(dict(case=label, expected=want, actual=actual, ok=actual == want), ensure_ascii=False))
    if actual != want:
        raise AssertionError(label)


def legacy(s):
    seed = json.loads((ROOT / "fixtures/seed.json").read_text("utf8"))
    eq("R0 GET /v1/lots", s.call("/v1/lots"), (200, seed))
    body = {"sample":"B04", "id":"Z71"}
    for action in ("review", "pass", "release"):
        path = "/v1/lots/BX-17/" + action
        data = {} if action == "release" else body
        eq("R0 POST " + path + str(data), s.call(path, data)[0], 200)
    s.stop()
    s.start()
    seed[1]["samples"][0]["reviews"].append({"id":"Z71","state":"passed"})
    seed[1]["released"] = True
    eq("R0 reopen", s.call("/v1/lots"), (200, seed))


cases = {"legacy":legacy}
def browser(s, action):
    import os
    import shutil
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        chrome = os.getenv("CHROME") or shutil.which("google-chrome") or shutil.which("chromium")
        if not chrome and os.name == "nt":
            chrome = str(Path(os.environ["ProgramFiles"]) / "Google/Chrome/Application/chrome.exe")
        b = p.chromium.launch(executable_path=chrome, headless=True, args=["--disable-background-networking"])
        try:
            page = b.new_page(viewport={"width":1120,"height":820})
            page.set_default_timeout(3500)
            page.goto(s.url)
            action(page)
        finally:
            b.close()


def old_ui(s):
    def steps(p):
        from playwright.sync_api import expect
        expect(p.get_by_text("首件 · 换模后第 1 件")).to_be_visible()
        p.locator("#AX-41 .release").click()
        expect(p.locator("#AX-41")).to_contain_text("已放行")
        eq("R0 UI AX-41 old release", s.call("/v1/lots")[1][0]["released"], True)
    browser(s, steps)

cases["old_ui"] = old_ui

def post(s, label, lot, action, body, status=200, v=2):
    path = f"/v{v}/lots/{lot}/{action}"
    code, result = s.call(path, body)
    eq(f"{label} POST {path} {body}", code, status)
    if code == 200:
        eq(label+" response lot", result["id"], lot)
    return result


def gate(s):
    for v in [1,2]:
        post(s,"R1","AX-41","release",{},409,v)
    post(s,"R1","AX-41","pass",{"sample":"A01","id":"Q101"},v=1)
    post(s,"R1","AX-41","release",{},409)
    post(s,"R1","AX-41","pass",{"sample":"A09","id":"Q109"})
    for v in [2,1]:
        eq("R1 released", post(s,"R1","AX-41","release",{},v=v)["released"], True)
    post(s,"R1","AX-41","review",{"sample":"A01","id":"new"},409,1)
    eq("R1 v1 v2 same",s.call("/v2/lots"),s.call("/v1/lots"))

cases["gate"] = gate

def orders(s):
    expected = {}
    for sid,rid,first,second,state in [
        ("A01","Q101","cancel","pass","cancelled"),
        ("A09","Q109","pass","cancel","passed")]:
        body = {"sample":sid,"id":rid}
        for action, code in [(first,200),(second,409),(first,200)]:
            post(s,"R2","AX-41",action,body,code)
        expected[rid] = dict(body,lot="AX-41",state=state)
        eq("R2 effective events",s.lab.events,expected)
    eq("R2 sends",len([r for r in s.lab.requests if r[0]=="/events"]),2)
    post(s,"R2","AX-41","release",{},409)
    s.stop()
    s.start()
    eq("R2 stored terminals",[x["reviews"][-1]["state"] for x in s.call("/v1/lots")[1][0]["samples"]],["cancelled","passed"])
    eq("R2 no historical sends",len(s.lab.requests),2)

cases["orders"] = orders

def replay(s):
    old = {"sample":"A01","id":"Q101"}
    new = {"sample":"A01","id":fresh_id(7)}
    post(s,"R3","AX-41","cancel",old)
    post(s,"R3","AX-41","review",new,v=1)
    post(s,"R3","AX-41","review",new)
    post(s,"R3","AX-41","pass",old,409,1)
    post(s,"R3","AX-41","pass",{"sample":"A09","id":"Q109"})
    post(s,"R3","AX-41","release",{},409,1)
    post(s,"R3","AX-41","pass",new,v=1)
    post(s,"R3","AX-41","release",{})
    post(s,"R3","AX-41","pass",new)
    s.stop()
    s.start()
    seed=json.loads((ROOT/"fixtures/seed.json").read_text("utf8"))
    a,b=seed[0]["samples"]
    a["reviews"]=[{"id":"Q101","state":"cancelled"},{"id":new["id"],"state":"passed"}]
    b["reviews"][0]["state"]="passed"
    seed[0]["released"]=True
    eq("R3 history and basis",s.call("/v1/lots"),(200,seed))
    eq("R3 one dispatch",len([r for r in s.lab.requests if r[0]=="/jobs"]),1)
    eq("R3 effective ids",sorted(s.lab.events),sorted(["Q109","Q101",new["id"]]))

cases["replay"] = replay

def race(s):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    def burst(tasks):
        barrier = Barrier(len(tasks))
        def run(task):
            barrier.wait(3)
            return s.call(*task)[0]
        with ThreadPoolExecutor(len(tasks)) as pool:
            return list(pool.map(run,tasks))
    prefix="/v2/lots/BX-17/"
    for turn in range(6):
        candidates=[dict(sample="B12",id=fresh_id(6)) for i in range(4)]
        codes=burst([(prefix+"review",b) for b in candidates])
        eq("R4 competing jobs "+str(candidates),sorted(codes),[200,409,409,409])
        win=candidates[codes.index(200)]
        # Release while a second known sample remains pending in round zero.
        if turn==0:
            guard=dict(sample="B04",id=fresh_id(8))
            post(s,"R4","BX-17","review",guard)
        tasks=[(prefix+"cancel",win),("/v1/lots/BX-17/pass",win),(prefix+"release",{})]
        codes=burst(tasks)
        eq("R4 race "+str(tasks),[sorted(codes[:2]),codes[2]],[[200,409],409])
        state=["cancelled","passed"][codes.index(200)]
        eq("R4 effective event",s.lab.events.get(win["id"]),dict(win,lot="BX-17",state=state))
        eq("R4 event count",len(s.lab.events),turn+1)
        s.stop()
        s.start()
        lot=s.call("/v2/lots")[1][1]
        eq("R4 final state", [lot["released"],lot["samples"][1]["reviews"][-1]],
           [False,dict(id=win["id"],state=state)])
    eq("R4 deliveries",len(s.lab.requests),13)

cases["race"] = race

def timeout(s):
    from concurrent.futures import ThreadPoolExecutor
    import time
    b={"sample":"B04","id":"TO-73"}
    path="/v2/lots/BX-17/review"
    s.lab.mode="slow"
    with ThreadPoolExecutor(1) as pool:
        begin=time.monotonic()
        future=pool.submit(s.call,path,b,"line-008")
        try:
            eq("R5 dispatched",s.lab.entered.wait(2),True)
            start=time.monotonic()
            snapshot=s.call("/v1/lots")[1][1]["samples"][0]["reviews"]
            eq("R5 pending visible during lab stall",snapshot,[{"id":"TO-73","state":"pending"}])
            eq("R5 read < 0.45s",time.monotonic()-start < .45,True)
            post(s,"R5","BX-17","release",{},409,1)
            eq("R5 slow lab",future.result()[0],504)
            eq("R5 bounded < 2s",time.monotonic()-begin<2,True)
        finally:
            s.lab.mode=""
            s.lab.resume.set()
    eq("R5 retry",s.call(path,b,"retry-009")[0],200)
    msg=dict(b,lot="BX-17",state="pending")
    eq("R5 trace and payload",s.lab.requests,[["/jobs","line-008",msg],["/jobs","retry-009",msg]])
    post(s,"R5","BX-17","pass",b)
    eq("R5 recovered",s.lab.events,{"TO-73":dict(msg,state="passed")})

cases["timeout"] = timeout

def lost(s):
    s.lab.mode="lost"
    body={"sample":"A09","id":"Q109"}
    post(s,"R5","AX-41","cancel",body)
    post(s,"R5","AX-41","pass",body,409,1)
    s.stop()
    s.lab.mode=""
    s.start()
    msg=dict(body,lot="AX-41",state="cancelled")
    eq("R5 ACK loss durable",s.call("/v1/lots")[1][0]["samples"][1]["reviews"],[{"id":"Q109","state":"cancelled"}])
    eq("R5 effective events",s.lab.events,{"Q109":msg})
    eq("R5 recovery attempts",s.lab.requests,[["/events","probe-17",msg]]*2)
    s.stop()
    s.start()
    eq("R5 ack cleared",len(s.lab.requests),2)

cases["lost"] = lost

def errors(s):
    import time
    import urllib.request
    import urllib.error
    before=s.call("/v1/lots")
    for lot,action,body,status,v in [
        ("BX-17","review",{"sample":"B04","id":"Q101"},409,1),
        ("AX-41","pass",{"sample":"A09","id":"Q101"},404,1),
        ("AX-41","cancel",{"sample":"A01","id":"Q101"},404,1),
        ("BX-17","review",{"sample":"B04","id":"x y"},400,2),
        ("BX-17","review",{"sample":"B04"},400,1),
        ("XX","release",{},404,2),
        ("BX-17","pass",{"sample":"X","id":"other"},404,2)]:
        post(s,"R7",lot,action,body,status,v)
    for data in [b"{",b"null",b"{}{}",b" "*5000+b"{}"]:
        try:
            s.http.open(urllib.request.Request(s.url+"/v1/lots/BX-17/release",data,{"Content-Type":"application/json"}),timeout=3)
            raise AssertionError("R7 malformed accepted")
        except urllib.error.HTTPError as e:
            eq("R7 malformed size "+str(len(data)),e.code,400)
    eq("R7 no side effects",s.lab.requests,[])
    s.stop()
    s.start()
    eq("R7 no changes",s.call("/v2/lots"),before)
    times=[]
    for _ in range(60):
        start=time.perf_counter()
        if s.call("/v2/lots")!=before:
            raise AssertionError("unstable read")
        times.append(round(1000*(time.perf_counter()-start),2))
    print("R7 GET n=60 p50_ms=%s p95_ms=%s max_ms=%s" % (sorted(times)[29], sorted(times)[56], max(times)))

cases["errors"] = errors

def ui(s):
    def steps(p):
        from playwright.sync_api import expect
        lot=p.locator("#AX-41")
        first=p.locator("#AX-41-A01")
        release=lot.locator(".release")
        expect(first).to_contain_text("首件 · 换模后第 1 件")
        expect(release).to_be_disabled()
        first.locator(".cancel").click()
        expect(first).to_contain_text("已取消")
        eq("R6 cancel click",s.lab.events["Q101"]["state"],"cancelled")
        expect(release).to_be_disabled()
        first.locator(".review").click()
        expect(first).to_contain_text("复检中")
        first.locator(".pass").click()
        expect(first).to_contain_text("通过")
        expect(release).to_be_disabled()
        post(s,"R6","AX-41","pass",{"sample":"A09","id":"Q109"},v=1)
        p.locator("#AX-41-A09 .cancel").click()
        expect(p.get_by_role("status")).to_contain_text("409")
        expect(release).to_be_enabled()
        release.click()
        expect(lot).to_contain_text("已放行")
        p.reload()
        expect(p.locator("#AX-41")).to_contain_text("已放行")
        eq("R6 refresh",s.call("/v1/lots")[1][0]["released"],True)
        eq("R6 notification count",len(s.lab.events),3)
        p.set_viewport_size({"width":390,"height":844})
        eq("R6 mobile overflow",p.evaluate("document.documentElement.scrollWidth > innerWidth"),False)
    browser(s,steps)

cases["ui"] = ui

def history(s):
    # v1 allowed more than one open ticket per sample. A newer pass cannot hide it.
    seed = json.loads((ROOT/"fixtures/seed.json").read_text("utf8"))
    lot = seed[1]
    lot["id"]="H-"+fresh_id(4)
    sample=lot["samples"][0]
    sample["id"]="S-"+fresh_id(4)
    sample["basis"]="扭矩 · 3.2 N·m"
    sample["reviews"]=[dict(id="open1",state="pending"),dict(id="done2",state="passed")]
    s.stop()
    (s.folder/"lots.json").write_text(json.dumps(seed),encoding="utf8")
    s.start()
    eq("R3 historical import",s.call("/v1/lots"),(200,seed))
    post(s,"R3",lot["id"],"release",{},409,1)
    post(s,"R3",lot["id"],"review",dict(sample=sample["id"],id="new3"),409)
    post(s,"R3",lot["id"],"pass",dict(sample=sample["id"],id="open1"))
    post(s,"R3",lot["id"],"release",{})
    eq("R3 historical sends",list(s.lab.events),["open1"])

cases["history"] = history

def overlap(s):
    from concurrent.futures import ThreadPoolExecutor
    s.lab.entered.clear()
    s.lab.resume.clear()
    s.lab.mode="slow"
    body=dict(sample="B12",id="overlap")
    path="/v2/lots/BX-17/review"
    with ThreadPoolExecutor(2) as pool:
        first=pool.submit(s.call,path,body)
        try:
            eq("R4 overlap in flight",s.lab.entered.wait(2),True)
            second=pool.submit(s.call,path,body)
            eq("R4 duplicate accepted or timed out",second.result()[0] in (200,504),True)
            eq("R4 one active dispatch",len(s.lab.requests),1)
            post(s,"R4","BX-17","cancel",body)
        finally:
            s.lab.mode=""
            s.lab.resume.set()
        eq("R4 dispatch result",first.result()[0] in (200,504),True)
    eq("R4 cancellation retained",s.call("/v1/lots")[1][1]["samples"][1]["reviews"],[dict(id="overlap",state="cancelled")])
    eq("R4 no phantom pass",s.lab.events["overlap"]["state"],"cancelled")

cases["overlap"] = overlap

def last(s):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    # The release command has no other pending sample to hide a bug behind.
    b=dict(id=fresh_id(6),sample="B12")
    post(s,"R4","BX-17","review",b)
    ops=["pass","cancel","release","pass","cancel","release"]
    rng.shuffle(ops)
    barrier=Barrier(len(ops))
    def issue(op):
        barrier.wait(4)
        return s.call("/v2/lots/BX-17/"+op,{} if op=="release" else b)[0]
    with ThreadPoolExecutor(len(ops)) as pool:
        codes=list(pool.map(issue,ops))
    attempts=list(zip(ops,codes))
    print("R4 concurrent",attempts)
    winner={op for op,code in attempts if code==200 and op!="release"}
    eq("R4 exactly one terminal",len(winner),1)
    event=winner.pop()
    for op,code in attempts:
        if op!="release":
            eq("R4 duplicate "+op,code,200 if op==event else 409)
        else:
            eq("R4 release code",code in ([200,409] if event=="pass" else [409]),True)
    state="passed" if event=="pass" else "cancelled"
    s.stop()
    s.start()
    lot=s.call("/v1/lots")[1][1]
    eq("R4 release response vs durable",lot["released"],("release",200) in attempts)
    eq("R4 last persisted",lot["samples"][1]["reviews"],[dict(id=b["id"],state=state)])
    eq("R4 last event",s.lab.events,{b["id"]:dict(b,state=state,lot="BX-17")})
    eq("R4 one send",len(s.lab.requests),2)

cases["last"] = last

if __name__ == "__main__":
    print("QA_SEED="+str(seed_value), flush=True)
    with tempfile.TemporaryDirectory() as folder:
        s = Session(sys.argv[1], folder)
        try:
            selected = sys.argv[2:] or [x for x in cases if x != "old_ui"]
            for i,name in enumerate(selected):
                cases[name](s)
                print("PASS", name, flush=True)
                if i+1 == len(selected):
                    break
                s.stop()
                reset(Path(folder))
                s.lab.events.clear()
                s.lab.requests.clear()
                s.lab.mode = ""
                s.lab.entered.clear()
                s.lab.resume.clear()
                s.start()
        finally:
            s.close()
