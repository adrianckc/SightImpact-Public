"""Verify a local default deployment against the bundled synthetic case, with AI off."""

import argparse
import json
from pathlib import Path

import httpx

NAME = "SightImpact"
PORT = 8769
TARGET = "sources"
CLOCKS = {
    "qradar": "deviceTime",
    "sentinel": "TimeGenerated",
    "splunk": "_time",
    "elastic": "@timestamp",
}
EXPECTED = {
    "Monthly HK cents saved": 690320,
    "Capabilities lost": 5,
    "Critical lost": 2,
    "Alternative savings cents": 653318
}
HEADERS = {"X-Local-Review": "1"}


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def envelope(profile, rows):
    """Build four export-shaped fixtures from the same synthetic rows."""
    key = CLOCKS[profile]
    records = [{key if k == "time" else k: v for k, v in row.items()} for row in rows]
    if profile == "qradar":
        return {"events": records}
    if profile == "sentinel":
        fields = sorted(set().union(*(r.keys() for r in records)))
        return {
            "tables": [{
                "name": "Results",
                "columns": [{"name": k} for k in fields],
                "rows": [[row.get(k) for k in fields] for row in records],
            }]
        }
    if profile == "splunk":
        return {"results": records, "preview": False}
    return {
        "hits": {
            "total": {"value": len(records), "relation": "eq"},
            "hits": [{"_source": r} for r in records],
        }
    }


def verify(client, pdf=False):
    for path, status in (("/health/live", "live"), ("/health/ready", "ready")):
        require(client.get(path).raise_for_status().json()["status"] == status, path)
    info = client.get("/examples").raise_for_status().json()
    fixture = Path(__file__).resolve().parent / "examples" / "01 Retire endpoint logs.json"
    case = json.loads(fixture.read_text(encoding="utf8"))
    require(info["name"] == NAME and info["ai"] is False, "Expected this tool with local AI off")
    require(info["cases"][fixture.stem] == case, "Unexpected example content")
    require(client.post("/analyze", json={}).status_code == 403, "Missing request guard")
    response = client.post("/analyze", headers=HEADERS, json=case).raise_for_status().json()
    require(response["tool"] == NAME and response["metrics"] == EXPECTED, "Unexpected finding")
    require(client.post("/explain", headers=HEADERS, json=case).status_code == 409, "AI enabled")

    rows = case[TARGET]
    before = {**case, TARGET: []}
    for profile in CLOCKS:
        upload = {
            "target": TARGET,
            "profile": profile,
            "data": json.dumps(envelope(profile, rows)),
        }
        result = client.post(
            "/import", headers=HEADERS, json={"case": before, "upload": upload}
        ).raise_for_status().json()
        audit = result["audit"]
        require(audit["profile"] == profile and audit["rows"] == len(rows), profile)
        require(not audit["warnings"] and result["review"]["metrics"] == EXPECTED, profile)
        print(f"{NAME} / {profile} / {len(rows)} rows OK")

    for language in ("en", "zh-HK"):
        body = {"case": case, "options": {"language": language, "masked": True}}
        html = client.post("/reports/html", headers=HEADERS, json=body).raise_for_status()
        require(f'<html lang="{language}">' in html.text, f"HTML {language}")
        if pdf:
            doc = client.post("/reports/pdf", headers=HEADERS, json=body).raise_for_status()
            require(doc.content.startswith(b"%PDF-") and b"%%EOF" in doc.content[-128:], f"PDF {language}")
    print(f"{NAME} / local AI off / masked en + zh-HK reports OK (PDF checked = {pdf})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--pdf", action="store_true", help="Render both PDF reports")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Invalid port")
    with httpx.Client(base_url=f"http://127.0.0.1:{args.port}", trust_env=False, timeout=45) as client:
        verify(client, args.pdf)
