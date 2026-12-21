"""Single-user loopback API and local CLI. No ticket, SIEM or control mutations."""

import argparse
import csv
import json
import os
from pathlib import Path
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware
import uvicorn

from adapters import unique
from stage_exchange import install_stage
from engine import NAME, PORT, RELEASE, Case, analyze, IMPORTS, apply_import
from extensions import install
from formats import PROFILES, Upload, digest
from reporting import Options, story, render, print_pdf

ROOT = Path(__file__).resolve().parent
LIMIT = 4_000_000
app = FastAPI(title=NAME, version=RELEASE, docs_url=None, redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


@app.middleware("http")
async def guard(request: Request, call_next):
    response = None
    if request.method == "POST":
        length = request.headers.get("content-length", "")
        if request.headers.get("X-Local-Review") != "1" or request.headers.get("origin") not in (
            None,
            "http://" + request.headers.get("host", ""),
        ):
            response = JSONResponse({"detail": "Local requests only"}, 403)
        elif not length.isascii() or not length.isdecimal() or len(length) > 10 or int(length) > LIMIT:
            response = JSONResponse({"detail": "Use a request under 4 MB"}, 413)
        elif request.headers.get("content-type", "").split(";")[0].lower() != "application/json":
            response = JSONResponse({"detail": "Use JSON"}, 415)
        else:
            try:
                raw = await request.body()
                if len(raw) != int(length):
                    raise ValueError
                json.loads(raw, object_pairs_hook=unique, parse_constant=reject_constant)
            except (ValueError, RecursionError, OverflowError):
                response = JSONResponse({"detail": "Check JSON syntax, duplicate fields and length"}, 422)
    if response is None:
        response = await call_next(request)
    response.headers.update(
        {
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'",
        }
    )
    return response


def reject_constant(_):
    raise ValueError("Invalid numeric constant")


@app.exception_handler(RequestValidationError)
async def invalid_request(request, exc):
    return JSONResponse({"detail": "Check the request fields and options"}, 422)


def checked(fn, *args):
    try:
        return fn(*args)
    except ValidationError as exc:
        item = exc.errors(include_input=False)[0]
        msg = ".".join(map(str, item["loc"])) + " " + item["msg"]
    except (
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        OverflowError,
        OSError,
        csv.Error,
        RecursionError,
    ) as exc:
        msg = str(exc)
    raise HTTPException(422, msg[:180] or "Invalid input")


@app.get("/")
def home():
    return FileResponse(ROOT / "static/index.html")


@app.get("/examples")
def examples():
    return dict(
        name=NAME,
        release=RELEASE,
        ai=bool(os.getenv("SOC_LOCAL_MODEL")),
        profiles=PROFILES,
        imports=IMPORTS,
        cases={
            f.stem: json.loads(f.read_text(encoding="utf8"))
            for f in sorted((ROOT / "examples").glob("*.json"))
        },
    )


@app.get("/health/live")
def live():
    return dict(status="live", release=RELEASE)


@app.get("/health/ready")
def ready():
    try:
        ok = all(
            (ROOT / "static" / name).stat().st_size > 0 for name in ("app.js", "app.css", "index.html")
        )
        first = next(iter(examples()["cases"].values()))
        ok = ok and analyze(first)["tool"] == NAME
    except Exception:
        ok = False
    return JSONResponse(dict(status="ready" if ok else "unavailable", release=RELEASE), 200 if ok else 503)


@app.get("/schema")
def schema():
    return Case.model_json_schema()


@app.post("/analyze")
def review(case: dict):
    fingerprint = checked(digest, case)
    return dict(checked(analyze, case), input_sha256=fingerprint)


@app.post("/import")
def load_export(case: dict, upload: Upload):
    proposed, audit = checked(apply_import, case, upload)
    report = review(proposed)
    return {"case": proposed, "audit": audit, "review": report}


def local_answer(prompt):
    model = os.getenv("SOC_LOCAL_MODEL")
    if not model:
        raise HTTPException(409, "Local AI disabled")
    try:
        port = int(os.getenv("SOC_LOCAL_PORT", "11434"))
        if not 1 <= port <= 65535:
            raise ValueError
        with httpx.Client(trust_env=False, timeout=90, follow_redirects=False) as client:
            response = client.post(
                f"http://127.0.0.1:{port}/v1/chat/completions",
                json={"model": model, "stream": False, "messages": [{"role": "user", "content": prompt}]},
            )
            answer = response.raise_for_status().json()["choices"][0]["message"]["content"]
            if not isinstance(answer, str) or not answer.strip():
                raise ValueError
            return answer[:4000]
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
        raise HTTPException(502, "Check the local model and port. Analysis is unchanged.") from None


def aggregate(report):
    # Every engine emits a fixed set of numeric metrics. Never send cases, text, or identifiers.
    return json.dumps(
        {k: v for k, v in report["metrics"].items() if isinstance(v, (float, int))}, sort_keys=True
    )


@app.post("/explain")
def explain(case: dict):
    data = aggregate(review(case))
    return {
        "note": local_answer(
            f"Suggest two short follow-up questions for a human {NAME} reviewer. "
            "No claims, conclusions or actions. The following values are aggregate scenario metrics only. "
            + data
        )
    }


@app.post("/reports/{kind}")
def export_report(kind: Literal["html", "pdf"], case: dict, options: Options):
    result = review(case)
    doc = checked(story, case, result, options)
    selected, ai = None, "off"
    if options.local_ai:
        if options.audience == "technical":
            raise HTTPException(422, "AI selection is only in the executive summary")
        try:
            keys = list(doc["checks"])
            answer = local_answer(
                "Choose one review key from "
                + json.dumps(keys)
                + " for these aggregate "
                + NAME
                + " metrics. Return the exact key only. "
                + aggregate(result)
            ).strip()
            if answer in keys:
                selected, ai = answer, "included"
            else:
                ai = "no-selection"
        except HTTPException as exc:
            if exc.status_code not in (409, 502):
                raise
            ai = "unavailable"
    synthetic = any(result["input_sha256"] == digest(c) for c in examples()["cases"].values())
    html = render(doc, options, selected, synthetic)
    filename = f"{NAME}-{options.language}-{options.audience}-masked.{kind}"
    headers = {"Content-Disposition": f'attachment; filename="{filename}"', "X-Report-AI": ai}
    if kind == "html":
        return Response(html, headers=headers, media_type="text/html")
    try:
        pdf = print_pdf(html)
    except Exception:
        raise HTTPException(503, "PDF renderer unavailable. Save HTML and print it instead.") from None
    return Response(pdf, headers=headers, media_type="application/pdf")


install(app, checked)
install_stage(app, NAME, analyze)


def main():
    parser = argparse.ArgumentParser(description=NAME)
    parser.add_argument("case", nargs="?", type=Path)
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--out", type=Path, help="New .json, .html or .pdf file")
    parser.add_argument("--language", choices=["en", "zh-HK"], default="en")
    parser.add_argument("--zone", choices=["UTC", "HKT"], default="UTC")
    parser.add_argument("--audience", choices=["full", "executive", "technical"], default="full")
    args = parser.parse_args()
    if args.case is None:
        if args.out or not 1 <= args.port <= 65535:
            parser.error("Supply a case before --out or check the port")
        uvicorn.run(
            app,
            host="127.0.0.1",
            port=args.port,
            access_log=False,
            proxy_headers=False,
            server_header=False,
        )
        return
    try:
        if args.case.stat().st_size > LIMIT:
            raise ValueError("Use a case under 4 MB")
        case = json.loads(
            args.case.read_text(encoding="utf-8-sig"),
            object_pairs_hook=unique,
            parse_constant=reject_constant,
        )
        if not isinstance(case, dict):
            raise ValueError("Supply a JSON object")
        if not args.out:
            print(json.dumps(review(case), indent=2, allow_nan=False))
            return
        kind = args.out.suffix.lower()[1:]
        if kind == "json":
            data = json.dumps(review(case), indent=2, allow_nan=False).encode()
        elif kind in ("pdf", "html"):
            data = export_report(
                kind, case, Options(language=args.language, zone=args.zone, audience=args.audience)
            ).body
        else:
            raise ValueError("Use .json, .html or .pdf")
        with args.out.open("xb") as output:
            output.write(data)
    except (HTTPException, OSError, ValueError, RecursionError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
