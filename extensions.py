"""Read a narrow, reviewable subset of detection metadata without executing queries."""

import json
import re
from typing import Literal
from pydantic import Field
from adapters import unique
from formats import Strict
from scope import Key
from engine import Case, Rule, analyze
from yaml_reader import read_yaml


class Request(Strict):
    case: dict
    kind: Literal["sigma", "sentinel"]
    text: str = Field(min_length=1, max_length=32768)
    assets: list[Key] = Field(min_length=1, max_length=80)


def sigma(text):
    doc = read_yaml(text)
    log = doc.get("logsource")
    if (
        not isinstance(log, dict)
        or not log
        or set(log) - {"category", "product", "service"}
        or not all(isinstance(v, str) and v.strip() for v in log.values())
    ):
        raise ValueError("Use a plain product, category or service binding")
    if "correlation" in doc or "filter" in doc:
        raise ValueError("Correlations and filters require manual paths")
    tags = doc.get("tags", [])
    if not isinstance(tags, list) or not all(isinstance(x, str) for x in tags):
        raise ValueError("Supply a list of ATT&CK tags")
    techniques = [t[7:].upper() for t in tags if re.fullmatch(r"attack\.t[0-9]{4}(?:\.[0-9]{3})?", t, re.I)]
    sel = doc.get("detection")
    if (
        not isinstance(sel, dict)
        or set(sel) != {"selection", "condition"}
        or sel["condition"] != "selection"
        or not isinstance(sel["selection"], dict)
    ):
        raise ValueError("Only one named selection mapping with condition selection is supported")
    fields = []
    for key, value in sel["selection"].items():
        if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9.]*([|](contains|endswith|startswith|all))*", key):
            raise ValueError("Unsupported selection field or modifier")
        vals = value if isinstance(value, list) else [value]
        if not vals or not all(type(v) in (int, str) for v in vals):
            raise ValueError("Use simple selection values")
        fields.append(key.split("|")[0])
    return doc.get("id"), doc.get("title"), techniques, log, fields, 1


def sentinel(text):
    doc = json.loads(text, object_pairs_hook=unique, parse_constant=reject)
    if (
        not isinstance(doc, dict)
        or doc.get("kind") != "Scheduled"
        or not isinstance(doc.get("properties"), dict)
    ):
        raise ValueError("Use one resolved Scheduled resource")
    obj = doc["properties"]
    if obj.get("enabled") is not True or not isinstance(obj.get("query"), str):
        raise ValueError("Use an enabled rule with a concrete query")
    period = obj.get("queryPeriod")
    stamp = re.fullmatch(r"P(?:([0-9]{1,4})D|T([0-9]{1,5})(H|M))", period or "")
    if not stamp:
        raise ValueError("Use a simple duration like P7D or PT6H")
    days, hours, unit = stamp.groups()
    minutes = int(days or 0) * 1440 + int(hours or 0) * (60 if unit == "H" else 1)
    parts = [x.strip() for x in obj["query"].split("|")]
    if len(parts) < 2 or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", parts[0]):
        raise ValueError("Use one table with explicit where or project fields")
    fields = []
    for i, part in enumerate(parts[1:]):
        match = re.fullmatch(
            r'where\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:==|!=)\s*(?:"[^"\\\r\n]*"|[0-9]+)', part
        )
        if match:
            fields.append(match[1])
        elif i == len(parts) - 2 and re.fullmatch(
            r"project\s+[A-Za-z_][A-Za-z0-9_]*(?:\s*,\s*[A-Za-z_][A-Za-z0-9_]*)*", part
        ):
            fields.extend(x.strip() for x in part[7:].split(","))
        else:
            raise ValueError(
                "Use simple where equality/inequality and a final project. Model complex queries manually."
            )
    return (
        doc.get("name"),
        obj.get("displayName"),
        obj.get("techniques"),
        {"table": parts[0]},
        fields,
        (minutes + 1439) // 1440,
    )


def reject(_):
    raise ValueError("Invalid number")


def convert(req):
    c = Case.model_validate(req.case)
    ident, title, techs, binding, fields, days = (sigma if req.kind == "sigma" else sentinel)(req.text)
    if not isinstance(techs, list) or not techs or not fields:
        raise ValueError("No explicit technique or field dependencies")
    sources = [s for s in c.sources if all(getattr(s, k) == v for k, v in binding.items())]
    if len(sources) != 1:
        raise ValueError("Bind the rule to exactly one source or add explicit paths manually")
    data = dict(
        id=ident,
        title=title,
        assets=req.assets,
        techniques=techs,
        origin=req.kind,
        paths=[[dict(source=sources[0].id, fields=sorted(set(fields)), days=days, sample=100)]],
    )
    rule = Rule.model_validate(data).model_dump()
    proposed = {**req.case, "rules": req.case["rules"] + [rule]}
    result = analyze(proposed)
    return dict(
        rule=rule, case=proposed, coverage=result["baseline"]["coverage"], lost=result["scenario"]["lost"]
    )


def install(app, checked):
    @app.post("/rule-preview")
    def preview(req: Request):
        return checked(convert, req)
