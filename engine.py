"""Evaluate detection dependencies and search a finite telemetry menu in HK cents."""

from itertools import product
import os
import sys
from math import prod
from typing import Annotated
from pydantic import Field, StrictBool, StrictInt, StringConstraints, model_validator

from formats import Strict, replace_rows
from scope import Key, Time, Scope, distinct

NAME, PORT, RELEASE = "SightImpact", 8769, "1.1.0"
IMPORTS = {
    "sources": {
        "fields": {
            "id": "str",
            "time": "clock",
            "fields": "list",
            "assets": "list",
            "daily_mb": "int",
            "ingest_cents": "int",
            "storage_cents": "int",
            "fixed_cents": "int",
            "days": "int",
            "sample": "int",
            "product": "str",
            "category": "str",
            "service": "str",
            "table": "str",
        },
        "optional": ["product", "category", "service", "table", "fixed_cents"],
        "limit": 40,
    }
}
Technique = Annotated[str, StringConstraints(pattern=r"^T[0-9]{4}(?:\.[0-9]{3})?$")]


class Level(Strict):
    days: StrictInt = Field(ge=1, le=3650)
    sample: StrictInt = Field(ge=0, le=100)


class Source(Level):
    id: Key
    time: Time
    assets: list[Key] = Field(min_length=1, max_length=80)
    fields: list[Key] = Field(min_length=1, max_length=300)
    daily_mb: StrictInt = Field(ge=0, le=10000000)
    ingest_cents: StrictInt = Field(ge=0, le=100000)
    storage_cents: StrictInt = Field(ge=0, le=100000)
    fixed_cents: StrictInt = Field(default=0, ge=0, le=100000000)
    product: Key | None = None
    category: Key | None = None
    service: Key | None = None
    table: Key | None = None


class Need(Strict):
    source: Key
    fields: list[Key] = Field(min_length=1, max_length=60)
    days: StrictInt = Field(default=1, ge=1, le=3650)
    sample: StrictInt = Field(default=100, ge=1, le=100)


class Rule(Strict):
    id: Key
    title: Key
    assets: list[Key] = Field(min_length=1, max_length=80)
    techniques: list[Technique] = Field(min_length=1, max_length=10)
    paths: list[list[Need]] = Field(min_length=1, max_length=10)
    origin: Key = "manual"


class Asset(Strict):
    id: Key
    critical: StrictBool


class Case(Scope):
    as_of: Time
    assets: list[Asset] = Field(min_length=1, max_length=80)
    sources: list[Source] = Field(min_length=1, max_length=40)
    rules: list[Rule] = Field(min_length=1, max_length=250)
    scenario: dict[Key, Level]
    menu: dict[Key, list[Level]]
    preserve_percent: StrictInt = Field(ge=0, le=100, default=100)

    @model_validator(mode="after")
    def coherent(self):
        for group in (self.sources, self.assets, self.rules):
            distinct(x.id for x in group)
        sources = {s.id for s in self.sources}
        assets = {a.id for a in self.assets}
        if (set(self.scenario) | set(self.menu)) - sources or any(len(v) > 30 for v in self.menu.values()):
            raise ValueError("Check source references and menu lengths")
        for s in self.sources:
            distinct(s.fields)
            distinct(s.assets)
            if s.time > self.as_of or set(s.assets) - assets:
                raise ValueError("Verify the source measurement date and assets")
        load = 0
        for rule in self.rules:
            distinct(rule.techniques)
            distinct(rule.assets)
            if set(rule.assets) - assets:
                raise ValueError("Unknown rule asset")
            for path in rule.paths:
                if not 1 <= len(path) <= 10 or {x.source for x in path} - sources:
                    raise ValueError("Each path needs one to ten known sources")
                distinct(n.source for n in path)
                for n in path:
                    distinct(n.fields)
                load += len(rule.assets) * len(rule.techniques) * len(path)
        if load > 20000:
            raise ValueError("Reduce the number of rule dependencies")
        return self


def apply_import(case, upload):
    return replace_rows(case, upload, IMPORTS)


def cost(s, level):
    if level.sample == 0:
        return 0
    amount = s.daily_mb * level.sample * (30 * s.ingest_cents + level.days * s.storage_cents)
    return s.fixed_cents + (amount + 50000) // 100000


def reasons(s, n, level, asset):
    problems = []
    if asset not in s.assets:
        problems.append("asset")
    if set(n.fields) - set(s.fields):
        problems.append("fields")
    if level.sample == 0:
        problems.append("offline")
    elif level.sample < n.sample:
        problems.append("sampling")
    if level.days < n.days and level.sample:
        problems.append("retention")
    return problems


def evaluate(c, sources, levels):
    active = {}
    missing = []
    for r in c.rules:
        for asset in r.assets:
            failed = []
            available = []
            for i, path in enumerate(r.paths):
                blockers = []
                for n in path:
                    src = sources[n.source]
                    codes = reasons(src, n, levels[n.source], asset)
                    if codes:
                        blockers.append(
                            dict(
                                source=n.source,
                                codes=codes,
                                missing_fields=sorted(set(n.fields) - set(src.fields)),
                            )
                        )
                if not blockers:
                    available.append(i + 1)
                else:
                    failed.append(dict(path=i + 1, needs=blockers))
            if available:
                for t in r.techniques:
                    active.setdefault((asset, t), []).append(dict(rule=r.id, paths=available))
            else:
                missing.append(dict(rule=r.id, asset=asset, failed=failed))
    amounts = {s: cost(sources[s], level) for s, level in levels.items()}
    return active, dict(
        cost_cents=sum(amounts.values()),
        by_source=amounts,
        levels={k: v.model_dump() for k, v in levels.items()},
        coverage=len(active),
        unavailable=missing,
    )


def reference_search(c, sources, baseline, proposed, existing, critical, required):
    """One bit per dependency path. AND per source, then OR paths per capability."""
    menus = {}
    for k, s in sources.items():
        unique = {}
        for level in [baseline[k], proposed[k], *c.menu.get(k, [])]:
            unique.setdefault((level.sample, level.days if level.sample else 0), level)
        menus[k] = list(unique.values())
    size = prod(map(len, menus.values()))
    if size > 20000 or size * max(1, len(existing)) > 3000000:
        raise ValueError(
            "Narrow the option sets. Maximum 20,000 combinations and 3 million capability checks."
        )
    blocked_paths = {k: [0] * len(opts) for k, opts in menus.items()}
    masks = {pair: 0 for pair in existing}
    flag = 1
    for rule in c.rules:
        for asset in rule.assets:
            for path in rule.paths:
                pairs = [(asset, t) for t in rule.techniques if (asset, t) in existing]
                if not pairs:
                    continue
                for pair in pairs:
                    masks[pair] |= flag
                for n in path:
                    for j, level in enumerate(menus[n.source]):
                        if reasons(sources[n.source], n, level, asset):
                            blocked_paths[n.source][j] |= flag
                flag <<= 1
    choices = [
        [(cost(sources[k], level), blocked_paths[k][i], level) for i, level in enumerate(menu)]
        for k, menu in menus.items()
    ]
    must = [v for k, v in masks.items() if k[0] in critical]
    best = None
    feasible = 0
    for combo in product(*choices):
        blocked = 0
        cents = 0
        for price, failed, _ in combo:
            blocked |= failed
            cents += price
        if any(not (mask & ~blocked) for mask in must):
            continue
        keep = sum(bool(mask & ~blocked) for mask in masks.values())
        if keep < required:
            continue
        feasible += 1
        churn = sum(baseline[k] != row[2] for k, row in zip(menus, combo))
        key = (cents, -keep, churn)
        if best is None or key < best[0]:
            best = key, {k: row[2] for k, row in zip(menus, combo)}
    if best is None:
        raise ValueError("Baseline must be feasible")
    return best[1], dict(combinations=size, feasible=feasible, required=required)


def search(c, sources, baseline, proposed, existing, critical, required):
    """Select the search implementation from an operator-only environment setting."""
    mode = os.getenv("SIGHTIMPACT_OPTIMIZER", "python")
    if mode == "python":
        return reference_search(c, sources, baseline, proposed, existing, critical, required)
    if mode != "rust":
        raise ValueError("SIGHTIMPACT_OPTIMIZER must be python or rust")
    from indexed_optimizer import configured_native, make_search

    return make_search(sys.modules[__name__], configured_native().solve)(
        c, sources, baseline, proposed, existing, critical, required
    )


def analyze(payload):
    c = Case.model_validate(payload)
    sources = {s.id: s for s in c.sources}
    critical = {a.id for a in c.assets if a.critical}
    base = {k: Level(sample=s.sample, days=s.days) for k, s in sources.items()}
    planned = {**base, **c.scenario}
    old, a = evaluate(c, sources, base)
    now, b = evaluate(c, sources, planned)
    required = (len(old) * c.preserve_percent + 99) // 100
    suggestion, stats = search(c, sources, base, planned, old, critical, required)
    opt, d = evaluate(c, sources, suggestion)
    universe = sorted({(asset, t) for rule in c.rules for asset in rule.assets for t in rule.techniques})
    pairs = [
        dict(
            asset=k[0],
            technique=k[1],
            critical=k[0] in critical,
            before=old.get(k, []),
            after=now.get(k, []),
            alternative=opt.get(k, []),
        )
        for k in universe
    ]
    for scope, result in [(now, b), (opt, d)]:
        result["lost"] = len(old.keys() - scope.keys())
        result["critical_lost"] = sum(asset in critical for asset, _ in old.keys() - scope.keys())
        result["gained"] = len(scope.keys() - old.keys())
        result["savings_cents"] = a["cost_cents"] - result["cost_cents"]
        result["passes"] = result["critical_lost"] == 0 and len(old) - result["lost"] >= required
    return dict(
        tool=NAME,
        version=1,
        release=RELEASE,
        case_id=c.case_id,
        baseline=a,
        scenario=b,
        alternative=d,
        search=stats,
        pairs=pairs,
        uncovered_before=len(universe) - len(old),
        metrics={
            "Monthly HK cents saved": b["savings_cents"],
            "Capabilities lost": b["lost"],
            "Critical lost": b["critical_lost"],
            "Alternative savings cents": d["savings_cents"],
        },
    )
