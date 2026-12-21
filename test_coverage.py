from copy import deepcopy
from itertools import product
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from unittest import TestCase
import json

from fastapi.testclient import TestClient
from app import app, examples
from engine import analyze
from test_runtime import HEAD


def independent_optimum(c):
    """Small exhaustive oracle. Evaluate every rule directly for each price point."""
    sources = {s["id"]: s for s in c["sources"]}

    def pairs_at(levels):
        def ok(need, asset):
            src = sources[need["source"]]
            rate, days = levels[src["id"]]
            return (
                asset in src["assets"]
                and set(need["fields"]).issubset(src["fields"])
                and days >= need.get("days", 1)
                and rate >= need.get("sample", 100)
            )

        return {
            (a, t)
            for r in c["rules"]
            for a in r["assets"]
            for t in r["techniques"]
            if any(all(ok(n, a) for n in path) for path in r["paths"])
        }

    base = pairs_at({k: (s["sample"], s["days"]) for k, s in sources.items()})
    critical = {a["id"] for a in c["assets"] if a["critical"]}

    def price(src, level):
        rate, days = level
        if not rate:
            return 0
        gb = Decimal(src["daily_mb"]) * rate / 100000
        return int(
            (gb * (30 * src["ingest_cents"] + days * src["storage_cents"])).quantize(
                Decimal(1), rounding=ROUND_HALF_UP
            )
        ) + src.get("fixed_cents", 0)

    choices = []
    for k, v in sources.items():
        levels = [v, c["scenario"].get(k, v), *c["menu"].get(k, [])]
        choices.append({(o["sample"], o["days"] if o["sample"] else 1) for o in levels})
    prices = []
    for batch in product(*choices):
        selected = dict(zip(sources, batch))
        current = pairs_at(selected)
        lost = base - current
        if any(a in critical for a, _ in lost) or 100 * len(current & base) < c["preserve_percent"] * len(
            base
        ):
            continue
        prices.append(sum(price(sources[k], v) for k, v in selected.items()))
    return min(prices), len(prices)


class Simulator(TestCase):
    def setUp(self):
        self.c, self.time, self.sample, self.gap = list(examples()["cases"].values())

    def test_exact_search_matches_direct_enumeration(self):
        for c in [self.c, self.time, self.sample, self.gap]:
            for floor in (0, 75, 90, 100):
                c["preserve_percent"] = floor
                r = analyze(c)
                self.assertEqual(
                    (r["alternative"]["cost_cents"], r["search"]["feasible"]), independent_optimum(c)
                )
                self.assertTrue(r["alternative"]["passes"])
                self.assertEqual(r["alternative"]["critical_lost"], 0)

    def test_endpoint_retirement(self):
        r = analyze(self.c)
        self.assertEqual(r["search"], dict(combinations=72, feasible=34, required=10))
        self.assertEqual(r["baseline"]["coverage"], 11)
        self.assertEqual(r["baseline"]["cost_cents"], 982680)
        self.assertEqual(r["scenario"]["savings_cents"], 690320)
        self.assertEqual(r["scenario"]["lost"], 5)
        self.assertEqual(r["scenario"]["critical_lost"], 2)
        self.assertEqual(r["alternative"]["savings_cents"], 653318)
        self.assertEqual(r["alternative"]["lost"], 1)

    def test_duplicate_detection_protects_pair(self):
        r = analyze(self.c)
        row = next(k for k in r["pairs"] if k["asset"] == "Payments" and k["technique"] == "T1071.001")
        self.assertEqual(len(row["before"]), 2)
        self.assertEqual(row["after"], [{"rule": "DET-03", "paths": [1]}])

    def test_and_dependencies_and_thresholds(self):
        self.time["scenario"]["Identity"]["days"] = 14
        self.assertEqual(analyze(self.time)["scenario"]["lost"], 3)
        self.time["scenario"]["Identity"]["days"] = 13
        self.assertEqual(analyze(self.time)["scenario"]["lost"], 5)
        self.time["scenario"]["Identity"]["days"] = 30
        self.assertEqual(analyze(self.time)["scenario"]["lost"], 0)
        self.time["scenario"]["Identity"]["sample"] = 99
        self.assertEqual(analyze(self.time)["scenario"]["lost"], 5)

    def test_preexisting_gaps_and_new_paths(self):
        r = analyze(self.gap)
        self.assertEqual(r["uncovered_before"], 3)
        self.assertEqual(r["scenario"]["gained"], 2)
        self.assertLess(r["scenario"]["savings_cents"], 0)
        self.assertEqual(
            r["baseline"]["unavailable"][0]["failed"][0]["needs"][0]["missing_fields"], ["CommandLine"]
        )

    def test_gains_cannot_offset_lost_requirements(self):
        self.gap["scenario"]["Identity"] = {"sample": 100, "days": 15}
        r = analyze(self.gap)
        self.assertEqual(r["scenario"]["gained"], 2)
        self.assertEqual(r["scenario"]["lost"], 3)
        self.assertFalse(r["scenario"]["passes"])

    def test_inactive_equivalence_and_rounding(self):
        self.c["menu"]["Endpoint"].append({"sample": 0, "days": 77})
        self.c["sources"][0].update(daily_mb=1, ingest_cents=0, storage_cents=5, days=100, fixed_cents=0)
        r = analyze(self.c)
        self.assertEqual(r["search"]["combinations"], 72)
        self.assertEqual(r["baseline"]["by_source"]["Endpoint"], 1)
        self.assertEqual(r["scenario"]["by_source"]["Endpoint"], 0)

    def test_small_and_empty_coverage(self):
        for s in self.c["sources"]:
            s["sample"] = 0
        result = analyze(self.c)
        self.assertEqual(result["uncovered_before"], 11)
        self.assertEqual(result["baseline"]["coverage"], 0)

    def test_invalid_dependencies_and_bounded_solver(self):
        for mutate in (
            lambda c: c["rules"][0].update(paths=[[]]),
            lambda c: c["sources"][0].update(time="2035-01-01T00:00:00Z"),
            lambda c: c["sources"][0].update(daily_mb=True),
            lambda c: c["rules"][0].update(techniques=["invalid"]),
            lambda c: c["assets"].append(c["assets"][0]),
            lambda c: c["scenario"].update(wrong={"days": 30, "sample": 0}),
            lambda c: c["rules"][0]["paths"][0][0].update(source="unknown"),
            lambda c: c.update(
                menu={s["id"]: [{"days": 10, "sample": n} for n in range(1, 16)] for s in c["sources"]}
            ),
        ):
            obj = deepcopy(self.c)
            mutate(obj)
            with self.assertRaises(ValueError):
                analyze(obj)


class Metadata(TestCase):
    def setUp(self):
        self.c = next(iter(examples()["cases"].values()))
        self.sigma = Path("rules/process.yml").read_text(encoding="utf8")
        self.arm = json.loads(Path("rules/identity.json").read_text(encoding="utf8"))
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def preview(self, kind, text):
        return self.client.post(
            "/rule-preview", headers=HEAD, json=dict(case=self.c, kind=kind, text=text, assets=["Payments"])
        )

    def test_sigma(self):
        data = self.preview("sigma", self.sigma).raise_for_status().json()
        self.assertEqual(data["rule"]["techniques"], ["T1036"])
        self.assertEqual(data["rule"]["paths"][0][0]["fields"], ["Image", "User"])
        self.assertEqual(data["coverage"], 12)
        self.assertNotIn("UnusualFolder", str(data))
        self.c = data["case"]
        self.assertEqual(self.preview("sigma", self.sigma).status_code, 422)

    def test_unsafe_or_unsupported_yaml_rejected(self):
        for txt in [
            self.sigma + "\ntitle: Duplicate",
            self.sigma.replace("condition: selection", "condition: any"),
            "x: &X a\ny: *X",
            self.sigma.replace("windows", "linux"),
            self.sigma.replace("User:", "User|re:"),
            self.sigma.replace("Image|contains:", "Image: !!str"),
            "[" * 1000,
            self.sigma.replace("attack.t1036", "tag"),
        ]:
            self.assertEqual(self.preview("sigma", txt).status_code, 422)

    def test_ambiguous_binding_rejected(self):
        self.c["sources"][1].update(product="windows", category="process_creation")
        self.assertEqual(self.preview("sigma", self.sigma).status_code, 422)

    def test_sentinel_period_and_field_projection(self):
        for period, days in [("P14D", 14), ("PT25H", 2), ("PT5M", 1)]:
            self.arm["properties"]["queryPeriod"] = period
            rule = self.preview("sentinel", json.dumps(self.arm)).raise_for_status().json()["rule"]
            self.assertEqual(
                rule["paths"][0][0],
                dict(
                    source="Identity",
                    days=days,
                    sample=100,
                    fields=["IPAddress", "ResultType", "UserPrincipalName"],
                ),
            )

    def test_sentinel_unsupported_query_never_yields_partial_path(self):
        for opts in [
            dict(enabled=False),
            dict(query="SigninLogs | join OtherTable | project IPAddress"),
            dict(query="Missing | project User"),
            dict(queryPeriod="P0D"),
            dict(query="SigninLogs | project A, B | where A == 1"),
        ]:
            sample = deepcopy(self.arm)
            sample["properties"].update(opts)
            self.assertEqual(self.preview("sentinel", json.dumps(sample)).status_code, 422)
