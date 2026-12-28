"""Offline whole-report parity, independent oracles and alternating benchmarks."""
import argparse
from contextlib import contextmanager
from copy import deepcopy
from decimal import Decimal, ROUND_HALF_UP
import hashlib
from itertools import product
import json
from pathlib import Path
import os
import platform
import random
import statistics
import struct
import sys
import time
import unittest

from indexed_optimizer import (Problem, Result, Native, make_search, python_prefix,
                               pack_problem, prepare)


def manifest_verify(repo):
    m=json.loads(Path(__file__).with_name("base_manifest.json").read_text(encoding="utf-8"))
    for f in m["files"]:
        b=(repo/f["path"]).read_bytes()
        if hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()!=f["sha"]:
            raise ValueError("Original baseline hash mismatch: "+f["path"])
    return len(m["files"])


@contextmanager
def replace_search(engine, replacement):
    old=engine.search
    engine.search=replacement
    try:
        yield
    finally:
        engine.search=old


def upstream_tests(engine, search, repo):
    # Each suite discovers original tests anew. In-process analyze uses selected
    # search. The CLI subprocess test intentionally remains original/unpatched.
    with replace_search(engine,search):
        suite=unittest.defaultTestLoader.discover(str(repo),pattern="test_*.py",
                                                 top_level_dir=str(repo))
        result=unittest.TextTestRunner(verbosity=1).run(suite)
    if not result.wasSuccessful():
        raise RuntimeError("Upstream tests failed")
    return result.testsRun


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


def problem_meta(engine,payload):
    c=engine.Case.model_validate(payload)
    sources={s.id:s for s in c.sources}
    base={k:engine.Level(sample=s.sample,days=s.days) for k,s in sources.items()}
    proposed={**base,**c.scenario}; existing,_=engine.evaluate(c,sources,base)
    critical={a.id for a in c.assets if a.critical}
    _,p=prepare(engine,c,sources,base,proposed,existing,critical,
                (len(existing)*c.preserve_percent+99)//100)
    bits=max([m.bit_length() for m in p.masks]+[row[1].bit_length() for menu in p.choices for row in menu]+[0])
    unions=set()
    # Compute the diversity diagnostic outside timing.
    for combo in product(*p.choices):
        blocked=0
        for _,mask,_ in combo:
            blocked |= mask
        unions.add(blocked)
    return {"combinations":p.size,"capability_checks_cap":p.size*max(1,len(p.masks)),
            "existing_capabilities":len(p.masks),"path_mask_bits":bits,
            "distinct_blocked_union_masks":len(unions),
            "distinct_option_masks_per_menu":[len({r[1] for r in menu}) for menu in p.choices]}


def analyze_with(engine,search,payload):
    with replace_search(engine,search):
        return engine.analyze(payload)


def parity(engine,cases,searches):
    n=0
    for payload in cases:
        expected=analyze_with(engine,searches["original_python"],payload)
        for name,search in searches.items():
            got=analyze_with(engine,search,payload)
            assert got==expected,(payload["case_id"],name)
        price,levels,stats=raw_oracle(payload)
        assert (expected["alternative"]["cost_cents"],expected["alternative"]["levels"],
                expected["search"])==(price,levels,stats),payload["case_id"]
        n+=1
    return n


def workloads(engine,workloads,searches):
    out=[]
    for label,payload in workloads:
        expected=analyze_with(engine,searches["original_python"],payload)
        # Actual independent raw-rule oracle all benchmark workloads, outside timing.
        price,levels,stats=raw_oracle(payload)
        assert (expected["alternative"]["cost_cents"],expected["alternative"]["levels"],
                expected["search"])==(price,levels,stats),(label,"raw-oracle")
        print("Independent benchmark oracle passed:",label,flush=True)
        for name,s in searches.items():
            assert analyze_with(engine,s,payload)==expected,(label,name)
        measurements={name:[] for name in searches}
        for r in range(9):
            order=list(searches)
            if r%2: order.reverse()
            # rotate start positions to reduce fixed sequential order bias.
            shift=(r//2)%len(order)
            order=order[shift:]+order[:shift]
            for name in order:
                start=time.perf_counter()
                actual=analyze_with(engine,searches[name],payload)
                measurements[name].append((time.perf_counter()-start)*1000)
                assert actual==expected,(label,name)
        out.append({"case":label,**problem_meta(engine,payload),
                    "feasible":expected["search"]["feasible"],
                    "median_full_analyze_ms":{name:round(statistics.median(v),3) for name,v in measurements.items()},
                    "samples_ms":{name:[round(x,3) for x in v] for name,v in measurements.items()}})
    return out


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--repo",type=Path,required=True)
    p.add_argument("--rust-lib",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    repo=args.repo.resolve(); output=args.output.resolve()
    native=Native(args.rust_lib)
    count=manifest_verify(repo)
    sys.path.insert(0,str(repo)); os.chdir(repo)
    os.environ["SOC_LOCAL_MODEL"]=""
    import engine,app,pydantic,fastapi
    original=engine.search
    searches={"original_python":original,
              "indexed_python":make_search(engine,python_prefix),
              "rust_cdylib":make_search(engine,native.solve)}
    runs={name:upstream_tests(engine,search,repo) for name,search in searches.items()}
    lows=low_level_checks(native)
    examples=list(app.examples()["cases"].values())
    cases=[]
    for payload in examples:
        for floor in (0,75,90,100):
            x=deepcopy(payload); x["preserve_percent"]=floor; cases.append(x)
    rng=random.Random(169)
    cases.extend(random_case(rng,i) for i in range(100))
    cases.append(tie_case())
    n=parity(engine,cases,searches)
    big=[("dense-cache-friendly-near-cap",near_case(True)),
         ("sparse-near-cap",near_case(False)),("diverse-near-cap",diverse_case())]
    data={"source_commit":"31e5133e6cc409e3577c23a357f2678a09e32480",
          "files_hash_verified_before":count,"environment":platform.platform(),
          "python_version":sys.version,"pydantic":pydantic.__version__,"fastapi":fastapi.__version__,
          "upstream_tests":runs,"upstream_scope":"In-process engine patched; original CLI subprocess unchanged",
          "independent_oracle_and_full_report_cases":n,"example_floor_variants":16,
          "seeded_random_payloads":100,"explicit_order_tie_case":1,"kernel_checks":lows,
          "workloads":workloads(engine,[("small",examples[0]),*big],searches),
          "benchmark_independent_raw_oracle":True,"samples_per_backend_per_workload":9,"memory":"NOT_MEASURED",
          "linux_native":"NOT_TESTED","files_hash_verified_after":manifest_verify(repo)}
    output.write_text(json.dumps(data,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(data,indent=2))


if __name__=="__main__":
    main()
