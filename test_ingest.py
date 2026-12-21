"""Exercise the complete import and re-analysis path using a real demo table."""

from copy import deepcopy
from unittest import TestCase
import json

from fastapi.testclient import TestClient
from app import app, examples
from engine import analyze
from formats import PROFILES
from test_runtime import HEAD

TARGET = "sources"
CLOCK = "time"


def wrap(profile, rows):
    if profile == "qradar":
        return {"events": rows}
    if profile == "sentinel":
        keys = sorted(set().union(*(r.keys() for r in rows)))
        return {
            "tables": [
                {
                    "name": "Results",
                    "columns": [{"name": k} for k in keys],
                    "rows": [[r.get(k) for k in keys] for r in rows],
                }
            ]
        }
    if profile == "splunk":
        return {"results": rows, "preview": False}
    if profile in {"elastic", "opensearch", "wazuh"}:
        return {
            "hits": {
                "total": {"value": len(rows), "relation": "eq"},
                "hits": [{"_source": r} for r in rows],
            }
        }
    if profile in {"graylog", "sumo"}:
        return {"messages": [{"message" if profile == "graylog" else "map": r} for r in rows]}
    if profile == "custom":
        return {"records": {"set": rows}}
    return rows


class ImportRoundTrip(TestCase):
    def test_snapshot_replays_through_every_profile(self):
        case = list(examples()["cases"].values())[0]
        expected = analyze(case)["metrics"]
        with TestClient(app) as client:
            for profile, (_, col) in PROFILES.items():
                with self.subTest(profile=profile):
                    rows = deepcopy(case[TARGET])
                    for row in rows:
                        row[col] = row.pop(CLOCK)
                    upload = {"target": TARGET, "profile": profile, "data": json.dumps(wrap(profile, rows))}
                    if profile == "custom":
                        upload["path"] = "records.set"
                    res = client.post(
                        "/import", headers=HEAD, json={"case": {**case, TARGET: []}, "upload": upload}
                    )
                    self.assertEqual(res.status_code, 200, res.text[:200])
                    out = res.json()
                    self.assertEqual(out["audit"]["rows"], len(rows))
                    self.assertEqual(out["case"]["profile"], profile)
                    self.assertEqual(out["review"]["metrics"], expected)
                    self.assertEqual(out["review"]["metrics"], analyze(out["case"])["metrics"])

    def test_partial_snapshot_never_replaces_table(self):
        case = list(examples()["cases"].values())[0]
        rows = deepcopy(case[TARGET])
        for row in rows:
            row["_time"] = row.pop(CLOCK)
        upload = {
            "target": TARGET,
            "profile": "splunk",
            "data": json.dumps({"preview": True, "results": rows}),
        }
        with TestClient(app) as client:
            r = client.post("/import", headers=HEAD, json={"case": case, "upload": upload})
            self.assertEqual(r.status_code, 422)
            self.assertNotIn("case", r.json())
