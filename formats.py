"""Project SIEM exports onto an explicit schema. Keep source calls outside the lab."""

from datetime import datetime, timezone
from hashlib import sha256
import json
import math

from pydantic import BaseModel, ConfigDict, Field
from adapters import read_export

PROFILES = {
    "qradar": ("QRadar", "deviceTime"),
    "sentinel": ("Sentinel", "TimeGenerated"),
    "splunk": ("Splunk", "_time"),
    "elastic": ("Elastic", "@timestamp"),
    "opensearch": ("OpenSearch", "@timestamp"),
    "wazuh": ("Wazuh", "timestamp"),
    "chronicle": ("Google SecOps", "metadata.eventTimestamp"),
    "arcsight": ("ArcSight", "endTime"),
    "graylog": ("Graylog", "timestamp"),
    "sumo": ("Sumo Logic", "_messagetime"),
    "generic": ("Generic", "time"),
    "custom": ("Custom", "time"),
}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Upload(Strict):
    target: str
    profile: str
    data: str = Field(max_length=3_800_000)
    mapping: dict[str, str] = {}
    path: str | None = None
    table: str | None = None
    settings: dict = {}


def digest(value):
    canonical = json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":"))
    return sha256(canonical.encode()).hexdigest()


def field(row, key):
    if key in row:
        return row[key]
    value = row
    for part in key.split("."):
        if not isinstance(value, dict):
            return None
        value = value.get(part)
    return value


def instant(raw):
    if isinstance(raw, bool) or not isinstance(raw, (float, int, str)):
        raise ValueError("Invalid timestamp")
    try:
        value = float(raw)
    except ValueError:
        stamp = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            raise ValueError("An explicit UTC offset is required")
        return stamp.astimezone(timezone.utc).isoformat()
    if not math.isfinite(value):
        raise ValueError("Non-finite timestamp")
    return datetime.fromtimestamp(value / 1000 if abs(value) >= 1e11 else value, timezone.utc).isoformat()


def convert(value, kind):
    if kind == "clock":
        return instant(value)
    if kind == "list":
        return [s.strip() for s in value.split("|") if s.strip()] if isinstance(value, str) else value
    if kind == "int" and isinstance(value, str) and value.isdecimal():
        return int(value)
    if kind == "bool" and isinstance(value, str) and value.lower() in ("true", "false"):
        return value.lower() == "true"
    if kind == "str" and isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return value


def project(upload, targets):
    if upload.target not in targets or upload.profile not in PROFILES:
        raise ValueError("Unknown destination or export profile")
    spec = targets[upload.target]
    fields = spec["fields"]
    if set(upload.mapping) - fields.keys() or any(not v.strip() for v in upload.mapping.values()):
        raise ValueError("Map known columns to non-empty field names")
    if upload.path and upload.table:
        raise ValueError("Choose a records path or a table, not both")
    clock = spec.get("clock", "time")
    mapping = {k: PROFILES[upload.profile][1] if k == clock else k for k in fields}
    mapping.update(upload.mapping)
    if len(set(mapping.values())) != len(mapping):
        raise ValueError("Use a distinct source column for each mapped field")
    batch = read_export(upload.data, upload.profile, upload.path or None, upload.table or None)
    if len(batch.rows) > spec.get("limit", 10000):
        raise ValueError("Export exceeds this destination's row limit")
    result = []
    for i, record in enumerate(batch.rows, 1):
        row = dict(record)
        if upload.profile == "qradar":
            for key in ("deviceTime", "eventCount"):
                choices = [v for k, v in row.items() if k.casefold() == key.casefold()]
                if choices:
                    if any(v != choices[0] for v in choices):
                        raise ValueError("Conflicting QRadar columns")
                    row[key] = choices[0]
            if str(row.get("eventCount", 1)) != "1":
                raise ValueError("Expand aggregate QRadar rows first")
        item = {}
        for target, origin in mapping.items():
            raw = field(row, origin)
            if raw is None or (raw == "" and fields[target] != "list"):
                if target in spec.get("optional", []):
                    continue
                raise ValueError(f"Row {i} is missing {target}")
            try:
                item[target] = convert(raw, fields[target])
            except (ValueError, TypeError, OverflowError, OSError):
                raise ValueError(f"Row {i} has invalid {target}") from None
        result.append(item)
    return result, dict(
        profile=upload.profile,
        format=batch.format,
        rows=len(result),
        warnings=batch.warnings,
        file_sha256=sha256(upload.data.encode()).hexdigest(),
        mapping=mapping,
    )


def replace_rows(case, upload, targets):
    rows, audit = project(upload, targets)
    if audit["warnings"]:
        raise ValueError("Incomplete export. Resolve pagination or search warnings first.")
    if not rows:
        raise ValueError("No records to review")
    if upload.settings:
        raise ValueError("This import does not accept extra settings")
    return {**case, upload.target: rows, "profile": upload.profile}, audit
