"""Cross-platform contracts for the local runtime, adapters and portable reports."""

from copy import deepcopy
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import subprocess
import sys

from fastapi.testclient import TestClient
from app import app, examples, NAME, RELEASE
from engine import analyze
from formats import Upload, PROFILES, project

HEAD = {"X-Local-Review": "1"}
SOURCE = {"events": {"fields": {"id": "str", "time": "clock", "action": "str"}}}


def encoded(profile, at="2026-12-01T10:01:00Z"):
    row = {"id": "EV-1", "action": "success", PROFILES[profile][1]: at}
    if profile == "qradar":
        row["devicetime"] = 1796119260000
        del row["deviceTime"]
        return {"events": [row]}
    if profile == "splunk":
        row["_time"] = "1796119260"
        return {"fields": list(row), "rows": [list(row.values())], "preview": False}
    if profile == "sentinel":
        return {
            "tables": [{"name": "T", "columns": [{"name": k} for k in row], "rows": [list(row.values())]}]
        }
    if profile in ("wazuh", "elastic", "opensearch"):
        return {"hits": {"total": {"relation": "eq", "value": 1}, "hits": [{"_source": row}]}}
    if profile == "chronicle":
        row["metadata"] = {"eventTimestamp": row.pop("metadata.eventTimestamp")}
    if profile in ("graylog", "sumo"):
        return {"messages": [{"message" if profile == "graylog" else "map": row}]}
    if profile == "custom":
        return {"payload": {"items": [row]}}
    return [row]


def upload(profile):
    return Upload(
        target="events",
        profile=profile,
        data=json.dumps(encoded(profile)),
        path="payload.items" if profile == "custom" else None,
    )


class ExportAdapters(TestCase):
    def test_all_twelve_encodings_converge(self):
        self.assertEqual(len(PROFILES), 12)
        for profile in PROFILES:
            with self.subTest(profile=profile):
                rows, audit = project(upload(profile), SOURCE)
                self.assertEqual(
                    rows, [{"id": "EV-1", "action": "success", "time": "2026-12-01T10:01:00+00:00"}]
                )
                self.assertEqual(audit["warnings"], [])
                self.assertEqual(audit["profile"], profile)
                self.assertEqual(len(audit["file_sha256"]), 64)

    def test_csv_and_jsonl_custom_mapping_offsets(self):
        a = Upload(
            target="events",
            profile="generic",
            mapping={"id": "ref", "time": "at", "action": "auth.code"},
            data="ref,at,auth.code\nR,2026-12-01T18:01:00+08:00,success\n",
        )
        rows, meta = project(a, SOURCE)
        self.assertEqual(rows[0]["time"], "2026-12-01T10:01:00+00:00")
        self.assertEqual(meta["format"], "CSV")
        a.data = '{"ref":"R","at":"2026-12-01T10:01:00Z","auth":{"code":"success"}}'
        a.data += "\n" + a.data.replace('"R"', '"S"')
        self.assertEqual(project(a, SOURCE)[0][0], rows[0])

    def test_partial_exports_flagged(self):
        for profile, change in [
            ("sentinel", {"error": {"code": "PartialError"}}),
            ("splunk", {"messages": ["limit"]}),
            ("qradar", {"nextPageToken": "t"}),
            ("opensearch", {"timed_out": True}),
            ("graylog", {"total_results": 20}),
            ("custom", {"truncated": True}),
        ]:
            obj = upload(profile)
            obj.data = json.dumps({**json.loads(obj.data), **change})
            self.assertTrue(project(obj, SOURCE)[1]["warnings"])

    def test_ambiguous_or_invalid_input_rejected(self):
        for profile, data in (
            ("splunk", '{"preview":true,"results":[]}'),
            ("qradar", '{"events":[{"id":"x","deviceTime":1,"action":"success","eventCount":2}]}'),
            ("generic", '{"id":"x","id":"y","time":1,"action":"x"}'),
            ("generic", "id,id,time\n1,2,3"),
            ("generic", "id,action,time\n1,success,2026-12-01T10:01:00"),
            ("generic", "id,action,time\n1,success,NaN"),
            ("generic", "id,action,time\n1,x"),
            ("sentinel", '{"tables":[{"rows":[[]],"columns":["a"]}]}'),
        ):
            with self.subTest(profile=profile), self.assertRaises(ValueError):
                project(Upload(target="events", profile=profile, data=data), SOURCE)


class Runtime(TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.samples = examples()["cases"]
        self.case = deepcopy(next(iter(self.samples.values())))

    def post(self, url, data):
        return self.client.post(url, json=data, headers=HEAD)

    def test_examples_are_repeatable_and_standalone(self):
        for case in self.samples.values():
            copy = deepcopy(case)
            r = self.post("/analyze", case).raise_for_status().json()
            self.assertEqual(case, copy)
            self.assertEqual(r["tool"], NAME)
            self.assertEqual(r["metrics"], analyze(copy)["metrics"])
            self.assertEqual(self.post("/analyze", case).json(), r)
            self.assertEqual(r["release"], RELEASE)
            self.assertEqual(len(r["input_sha256"]), 64)

    def test_health_guard_and_nonreflective_errors(self):
        self.assertEqual(self.client.get("/health/live").json()["status"], "live")
        self.assertEqual(self.client.get("/health/ready").json()["status"], "ready")
        self.assertEqual(self.client.get("/", headers={"Host": "other.invalid"}).status_code, 400)
        for hdr in ({}, {"Origin": "https://other.invalid", **HEAD}):
            r = self.client.post("/analyze", json=self.case, headers=hdr)
            self.assertEqual(r.status_code, 403)
            self.assertEqual(r.headers["cache-control"], "no-store")
        for raw in ['{"a":1,"a":2}', '{"x":NaN}']:
            res = self.client.post(
                "/analyze", content=raw, headers={**HEAD, "Content-Type": "application/json"}
            )
            self.assertEqual(res.status_code, 422)
        self.assertEqual(self.client.post("/analyze", content="{}", headers=HEAD).status_code, 415)
        self.assertEqual(
            self.client.post(
                "/analyze", json={}, headers={**HEAD, "Content-Length": "4000001"}
            ).status_code,
            413,
        )
        self.assertNotIn(
            "secret sentinel", self.post("/reports/html", {"case": "secret sentinel", "options": {}}).text
        )

    def test_report_masks_and_reproduces_each_sample(self):
        for sample in self.samples.values():
            for lang in ("en", "zh-HK"):
                r = self.post(
                    "/reports/html", {"case": sample, "options": {"language": lang, "zone": "HKT"}}
                )
                self.assertEqual(r.status_code, 200, r.text[:180])
                self.assertIn('lang="' + lang + '"', r.text)
                self.assertNotIn(sample["case_id"], r.text)
                self.assertNotIn("<script", r.text)
                self.assertEqual(r.headers["X-Report-AI"], "off")
                self.assertIn("TECHNICAL REVIEW" if lang == "en" else "技術覆核", r.text)
                self.assertIn("HKT", r.text)
                if sample == self.case:
                    path = Path("samples") / f"{NAME}-{lang}.html"
                    self.assertEqual(path.read_text(encoding="utf8"), r.text)

    def test_audience_and_pdf_fallback(self):
        for mode, marker in (("executive", "TECHNICAL REVIEW"), ("technical", "EXECUTIVE SUMMARY")):
            args = {"case": self.case, "options": {"audience": mode}}
            self.assertNotIn(marker, self.post("/reports/html", args).raise_for_status().text)
        with patch("app.print_pdf", side_effect=RuntimeError):
            self.assertEqual(self.post("/reports/pdf", args).status_code, 503)
            self.assertEqual(self.post("/reports/html", args).status_code, 200)
        args["options"]["masked"] = False
        self.assertEqual(self.post("/reports/html", args).status_code, 422)

    def test_default_no_model_or_network(self):
        with patch.dict(os.environ, SOC_LOCAL_MODEL=""), patch("app.httpx.Client") as m:
            self.assertEqual(self.post("/explain", self.case).status_code, 409)
            out = self.post("/reports/html", {"case": self.case, "options": {"local_ai": True}})
            self.assertEqual(out.status_code, 200)
            self.assertEqual(out.headers["X-Report-AI"], "unavailable")
            self.post("/analyze", self.case).raise_for_status()
            m.assert_not_called()

    def test_model_cannot_insert_untrusted_content(self):
        baseline = self.post("/analyze", self.case).json()
        with (
            patch.dict(os.environ, SOC_LOCAL_MODEL="local", SOC_LOCAL_PORT="11555"),
            patch("app.httpx.Client") as m,
        ):
            post = m.return_value.__enter__.return_value.post
            post.return_value.raise_for_status.return_value.json.return_value = {
                "choices": [{"message": {"content": "<untrusted>"}}]
            }
            args = {"case": self.case, "options": {"local_ai": True}}
            res = self.post("/reports/html", args)
            self.assertEqual(res.headers["X-Report-AI"], "no-selection")
            self.assertNotIn("untrusted", res.text)
            self.assertEqual(post.call_args.args[0], "http://127.0.0.1:11555/v1/chat/completions")
            payload = json.dumps(post.call_args.kwargs)
            self.assertNotIn(self.case["case_id"], payload)
            self.assertNotIn("example.invalid", payload)
            self.assertNotIn("2026-12-", payload)
            self.assertFalse(m.call_args.kwargs["trust_env"])
            self.assertFalse(m.call_args.kwargs["follow_redirects"])
            self.assertEqual(self.post("/analyze", self.case).json(), baseline)

    def test_cli_never_overwrites_output(self):
        with TemporaryDirectory() as temp:
            target = Path(temp) / "review.html"
            case = sorted(Path("examples").glob("*.json"))[0]
            args = [sys.executable, "app.py", str(case), "--language", "zh-HK", "--out", str(target)]
            subprocess.run(args, check=True, capture_output=True)
            self.assertIn("管理層摘要", target.read_text(encoding="utf8"))
            self.assertNotEqual(subprocess.run(args, capture_output=True).returncode, 0)
