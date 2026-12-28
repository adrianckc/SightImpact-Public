"""Fail-closed native integration acceptance: raw-rule oracle, full reports, API and CLI."""
from copy import deepcopy
from decimal import Decimal, ROUND_HALF_UP
from itertools import product
import json
import os
from pathlib import Path
import random
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from fastapi.testclient import TestClient
from indexed_optimizer import (Problem, Result, configured_native, python_prefix,
                               pack_problem)
import engine
import app

def level(v):
    return {"sample":v["sample"],"days":v["days"]}


def raw_oracle(c):
    """Independent direct rule evaluation, decimal pricing, stable ordered product."""
    sources={s["id"]:s for s in c["sources"]}
    base={k:level(s) for k,s in sources.items()}
    crit={a["id"] for a in c["assets"] if a["critical"]}

    def pairs(selected):
        result=set()
        for rule in c["rules"]:
            for asset in rule["assets"]:
                for path in rule["paths"]:
                    good=True
                    for need in path:
                        s=sources[need["source"]]
                        v=selected[need["source"]]
                        if not (asset in s["assets"]
                                and all(x in s["fields"] for x in need["fields"])
                                and v["sample"]>=need.get("sample",100)
                                and v["days"]>=need.get("days",1)):
                            good=False
                            break
                    if good:
                        result.update((asset,t) for t in rule["techniques"])
                        break
        return result

    def price(s,v):
        if v["sample"]==0:
            return 0
        amount=Decimal(s["daily_mb"])*v["sample"]*(30*s["ingest_cents"]+v["days"]*s["storage_cents"])/100000
        return s.get("fixed_cents",0)+int(amount.quantize(Decimal(1),rounding=ROUND_HALF_UP))

    existing=pairs(base)
    must={p for p in existing if p[0] in crit}
    required=(len(existing)*c["preserve_percent"]+99)//100
    menus=[]
    for k,s in sources.items():
        seen=set()
        row=[]
        for v in [base[k],c["scenario"].get(k,base[k]),*c["menu"].get(k,[])]:
            v=level(v)
            key=(v["sample"],v["days"] if v["sample"] else 0)
            if key not in seen:
                seen.add(key)
                row.append(v)
        menus.append(row)
    best=None
    feasible=0
    n=0
    for combo in product(*menus):
        n+=1
        selected=dict(zip(sources,combo))
        coverage=pairs(selected)
        keep=len(coverage & existing)
        if not must<=coverage or keep<required:
            continue
        feasible+=1
        key=(sum(price(sources[k],v) for k,v in selected.items()), -keep,
             sum(v!=base[k] for k,v in selected.items()))
        if best is None or key<best[0]:
            best=key,selected
    assert best is not None
    return best[0][0], best[1], {"combinations":n,"feasible":feasible,"required":required}


def kernel_oracle(p):
    """Independent flat exhaustive product (including full arbitrary-width integers)."""
    best=None
    feasible=0
    for indices in product(*(range(len(m)) for m in p.choices)):
        rows=[m[i] for i,m in zip(indices,p.choices)]
        blocked=0
        for row in rows:
            blocked |= row[1]
        coverage=[bool(x & ~blocked) for x in p.masks]
        keep=sum(coverage)
        if keep<p.required or any(flag and not good for flag,good in zip(p.critical_flags,coverage)):
            continue
        feasible+=1
        key=sum(x[0] for x in rows),-keep,sum(x[2] for x in rows)
        if best is None or key<best[0]: best=(key,indices)
    if best is None: return None
    k,i=best
    return Result(i,k[0],-k[1],k[2],feasible)


def source(sid,assets,sample=100,days=30,daily_mb=1000,ingest_cents=1,storage_cents=1,fixed_cents=0):
    return {"id":sid,"time":"2026-12-01T10:00:00Z","assets":assets,
            "fields":["F0","F1"],"daily_mb":daily_mb,"ingest_cents":ingest_cents,
            "storage_cents":storage_cents,"fixed_cents":fixed_cents,"sample":sample,"days":days}


def random_case(rng,i):
    n_assets=rng.randint(1,5); n_sources=rng.randint(1,4)
    ids=[f"A{n}" for n in range(n_assets)]; sids=[f"S{n}" for n in range(n_sources)]
    assets=[{"id":a,"critical":rng.choice([True,False])} for a in ids]
    sources=[]; menu={}; scenario={}
    for sid in sids:
        s=source(sid,rng.sample(ids,rng.randint(1,len(ids))),
                 sample=rng.choice([0,25,50,100]),days=rng.choice([1,5,30,3650]),
                 daily_mb=rng.choice([0,1,1000,10000000]),ingest_cents=rng.choice([0,1,100000]),
                 storage_cents=rng.choice([0,1,100000]),fixed_cents=rng.choice([0,100000000]))
        s["fields"]=rng.sample(["F0","F1"],rng.randint(1,2)); sources.append(s)
        menu[sid]=[{"sample":rng.choice([0,25,50,100]),"days":rng.choice([1,5,30,3650])}
                   for _ in range(rng.randint(0,3))]
        if rng.choice([True,False]):
            scenario[sid]={"sample":rng.choice([0,25,50,100]),"days":rng.choice([1,5,30,3650])}
    rules=[]
    for j in range(rng.randint(1,5)):
        paths=[]
        for _ in range(rng.randint(1,4)):
            paths.append([{"source":sid,"fields":[rng.choice(["F0","F1","Missing"])],
                           "days":rng.choice([1,5,30]),"sample":rng.choice([25,50,100])}
                          for sid in rng.sample(sids,rng.randint(1,len(sids)))])
        rules.append({"id":f"R{j}","title":f"Rule {j}","assets":rng.sample(ids,rng.randint(1,len(ids))),
                      "techniques":rng.sample(["T1000","T1001","T1002"],rng.randint(1,3)),
                      "paths":paths})
    return {"case_id":f"SYN-{i}","profile":"generic","as_of":"2026-12-02T00:00:00Z",
            "assets":assets,"sources":sources,"rules":rules,"scenario":scenario,"menu":menu,
            "preserve_percent":rng.choice([0,33,75,90,100])}


def near_case(dense):
    ids=[f"A{i}" for i in range(12)]; sids=[f"S{i}" for i in range(4)]
    sources=[source(sid,ids,100,3650,1000+i*1000,10,20,100)
             for i,sid in enumerate(sids)]
    menu={sid:[{"sample":100,"days":j} for j in range(1,n)]
          for sid,n in zip(sids,[20,10,10,10])}
    scenario={sid:{"sample":100,"days":1} for sid in sids}
    rules=[]
    for j in range(8):
        if dense:
            paths=[[{"source":sid,"fields":["F0"],"sample":100,"days":1}] for sid in sids]
        else:
            paths=[[{"source":sid,"fields":["F0"],"sample":100,"days":3650} for sid in sids]]
        rules.append({"id":f"R{j}","title":f"Rule {j}","assets":ids,
                      "techniques":[f"T{1000+t}" for t in range(10)],"paths":paths})
    return {"case_id":"DENSE" if dense else "SPARSE","profile":"generic",
            "as_of":"2026-12-02T00:00:00Z","assets":[{"id":a,"critical":i<3} for i,a in enumerate(ids)],
            "sources":sources,"rules":rules,"scenario":scenario,"menu":menu,"preserve_percent":90}


def diverse_case():
    # Same near-cap menu size, but staggered thresholds across many distinct
    # alternative paths create genuinely varied unions, not a repeated-zero mask.
    c = near_case(True)
    c["case_id"]="DIVERSE"
    ids=[a["id"] for a in c["assets"]]
    sids=[z["id"] for z in c["sources"]]
    rng=random.Random(411)
    c["assets"]=[{"id":a,"critical":a=="A0"} for a in ids]
    c["preserve_percent"]=65
    c["rules"]=[]
    for a_i,a in enumerate(ids):
        for t in range(10):
            paths=[]
            if a=="A0":
                # Critical pair remains available for all option combinations.
                paths.append([{"source":sids[t%4],"fields":["F0"],"sample":100,"days":1}])
            else:
                selected=rng.sample(sids,rng.randint(1,3))
                for sid in selected:
                    high=19 if sid=="S0" else 9
                    paths.append([{"source":sid,"fields":["F0"],"sample":100,
                                   "days":rng.randint(2,high)}])
                # Distinct multi-need path adds genuine OR/AND coverage.
                paths.append([{"source":sid,"fields":["F1"],"sample":100,
                               "days":rng.randint(2,19 if sid=="S0" else 9)}
                              for sid in rng.sample(sids,2)])
            c["rules"].append({"id":f"R{a_i}-{t}","title":f"Rule {a_i}-{t}",
                               "assets":[a],"techniques":[f"T{1000+t}"],"paths":paths})
    return c


def tie_case():
    # Baseline expensive; two lower-price choices round to same value and cover.
    return {"case_id":"TIE","profile":"generic","as_of":"2026-12-02T00:00:00Z",
            "assets":[{"id":"A0","critical":True}],
            "sources":[source("S0",["A0"],100,100,1,0,100,0)],
            "rules":[{"id":"R0","title":"Tie","assets":["A0"],"techniques":["T1000"],
                      "paths":[[{"source":"S0","fields":["F0"],"sample":25,"days":1}]]}],
            "scenario":{"S0":{"sample":100,"days":1}},
            "menu":{"S0":[{"sample":50,"days":1},{"sample":0,"days":7},{"sample":0,"days":9}]},
            "preserve_percent":100}


def low_level_checks(native):
    rng=random.Random(817)
    fixed=[
      Problem((((0,1<<130,0),(3,0,1),(3,0,1)),),(1<<130,),(True,),1),
      Problem((((2,2,0),(2,0,1),(2,0,0),(2,0,0)),),(1,2),(False,False),0),
      Problem((((5,0,0),(1,0,1)),),(),(),0),
      Problem((((1,1,0),),),(1,),(True,),1),
      Problem((((2**63-1,0,0),),((2**63-1,0,0),)),(1<<19999,),(True,),1),
    ]
    cases=list(fixed)
    for i in range(250):
        bits=rng.choice([1,8,65,130,513])
        n=rng.randint(1,4)
        rows=tuple(tuple((rng.randint(0,5),rng.getrandbits(bits),rng.randrange(2))
                         for _ in range(rng.randint(1,4))) for _ in range(n))
        masks=tuple(rng.getrandbits(bits) for _ in range(rng.randint(0,10)))
        flags=tuple(rng.choice([True,False]) for _ in masks)
        cases.append(Problem(rows,masks,flags,rng.randint(0,len(masks))))
    for p in cases:
        expected=kernel_oracle(p)
        for s in [python_prefix,native.solve]:
            try: got=s(p)
            except ValueError:
                if expected is not None: raise
            else:
                assert got==expected,(got,expected,p)
    # Both Python entrypoints reject invalid dimensions, invalid flags and overflow.
    invalid=[
        Problem((),(),(),0),
        Problem((((0,-1,0),),),(),(),0),
        Problem((((0,0,2),),),(),(),0),
        Problem((((0,0,0),),),(1,),(False,),2),
        Problem((((2**64-1,0,0),),((1,0,0),)),(),(),0),
        Problem(tuple(tuple((i,0,0) for i in range(32)) for _ in range(3)),(),(),0),
        Problem((((1,1<<20000,0),),),(),(),0),
    ]
    for p in invalid:
        for s in [python_prefix,native.solve]:
            try: s(p)
            except ValueError: pass
            else: raise AssertionError("Invalid input accepted")
    packet,_=pack_problem(fixed[0])
    bad_packets=[b"BAD!"+packet[4:],packet[:-1],packet+b"\0"]
    for bad in bad_packets:
        rc,out=native.raw(bad,36)
        assert rc==2 and not any(out)
    rc,out=native.raw(packet,40)
    assert rc==1 and not any(out)
    return {"valid_or_impossible_kernel_cases":len(cases),"invalid_problem_cases":len(invalid),
            "malformed_packet_cases":len(bad_packets),"wrong_output_length_cases":1}




def main():
    root = Path(__file__).resolve().parent
    os.chdir(root)
    os.environ["SOC_LOCAL_MODEL"] = ""
    # Missing library and invalid mode must fail explicitly, not silently run Python.
    with patch.dict(os.environ, {"SIGHTIMPACT_OPTIMIZER": "invalid"}):
        assert app.ready().status_code == 503
    # Exercise the actual unavailable loader without changing the real release library.
    configured_native.cache_clear()
    with TemporaryDirectory() as empty, patch.dict(os.environ, {"SIGHTIMPACT_OPTIMIZER": "rust"}), patch(
            "indexed_optimizer.__file__", str(Path(empty) / "indexed_optimizer.py")):
        assert app.ready().status_code == 503
        with TestClient(app.app) as client:
            case = list(app.examples()["cases"].values())[0]
            res = client.post("/analyze", headers={"X-Local-Review": "1"}, json=case)
            assert res.status_code == 422 and "Native optimizer unavailable" in res.text
    configured_native.cache_clear()
    native = configured_native()
    low = low_level_checks(native)
    examples = list(app.examples()["cases"].values())
    cases = []
    for payload in examples:
        for floor in (0, 75, 90, 100):
            x = deepcopy(payload)
            x["preserve_percent"] = floor
            cases.append(x)
    rng = random.Random(169)
    cases.extend(random_case(rng, i) for i in range(100))
    cases.extend([tie_case(), near_case(True), near_case(False), diverse_case()])
    for payload in cases:
        with patch.dict(os.environ, {"SIGHTIMPACT_OPTIMIZER": "python"}):
            expected = engine.analyze(payload)
        with patch.dict(os.environ, {"SIGHTIMPACT_OPTIMIZER": "rust"}):
            got = engine.analyze(payload)
        assert got == expected, payload["case_id"]
        price, levels, stats = raw_oracle(payload)
        assert (got["alternative"]["cost_cents"], got["alternative"]["levels"],
                got["search"]) == (price, levels, stats), payload["case_id"]
    # Actual public API route and actual CLI subprocess on each backend.
    fixture = root / "examples" / "01 Retire endpoint logs.json"
    headers = {"X-Local-Review": "1"}
    outputs = []
    for mode in ("python", "rust"):
        with patch.dict(os.environ, {"SIGHTIMPACT_OPTIMIZER": mode}):
            with TestClient(app.app) as client:
                assert client.get("/health/ready").status_code == 200
                a = client.post("/analyze", headers=headers, json=examples[0])
                assert a.status_code == 200, a.text
                api = a.json()
            cli = json.loads(subprocess.check_output(
                [sys.executable, str(root / "app.py"), str(fixture)], cwd=root))
            assert api == cli
            outputs.append(api)
    assert outputs[0] == outputs[1]
    print(json.dumps({"full_report_and_independent_raw_oracle": len(cases),
                      "kernel": low, "api_cli_parity": True,
                      "invalid_and_unavailable_readiness": True}, indent=2))


if __name__ == "__main__":
    main()
