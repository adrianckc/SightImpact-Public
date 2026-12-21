# Local operation and evidence handling

Use a trusted, single-user workstation with Python 3.12 or newer. Install into a new environment. The React bundles are included. Node is only needed to rebuild them.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python app.py
```

On Linux or macOS use `.venv/bin/python` instead. For the remaining examples use the interpreter with the requirements installed. On Windows, `Start.cmd` starts the local service. Use the URL in the README. Stop with Ctrl+C. Keep the listener on loopback. There is no login, server-side case store or multi-tenant isolation. Do not publish the port.

## Import contract

Open **SIEM import**, choose the destination, then choose the source profile. Review the displayed fields and the case scope. Use UTF-8 CSV, JSON or JSONL. Map canonical names to source columns, for example `{"id":"RecordId","time":"EventTime"}` when those fields are in the destination. Literal keys take precedence over dotted paths. Keep offsets in ISO timestamps. Epoch seconds and modern milliseconds are supported for the designated clock. For lists in CSV use `|`. Boolean strings must be `true` or `false`.

| Profile | Container or row shape | Default event clock |
|---|---|---|
| QRadar | Ariel `events` or rows, one event per row | `deviceTime` |
| Sentinel | [Log Analytics table](https://learn.microsoft.com/en-us/azure/azure-monitor/logs/api/response-format), select a table if needed | `TimeGenerated` |
| Splunk | Final results, fields plus rows/columns, JSONL result objects | `_time` |
| Elastic / OpenSearch | `hits.hits[]._source` or rows | `@timestamp` |
| Wazuh | Search hits or rows | `timestamp` |
| Google SecOps | Scoped UDM rows | `metadata.eventTimestamp` |
| ArcSight | Scoped rows | `endTime` |
| Graylog / Sumo Logic | Message envelopes or rows | `timestamp` / `_messagetime` |
| Generic / Custom | Rows or custom object path such as `result.data` | `time` |

These are editable export presets. Confirm the time, aggregation, scope and field meanings for your own SIEM. Enrich the rows with the destination-specific fields before import. Some destinations are inventories with no time field. **Preview import** validates the proposed case and shows the mapped row count, warnings and proposed JSON. **Apply import** replaces the selected table or appends a scoped evidence record where indicated. Recheck linked records from other tables. Save your original input before switching or applying. Unverified data limits inference. The twelve adapter tests exercise synthetic shapes and cannot establish live vendor parity.

The evidence reader is adapted from the [MissedSignal v1.0 adapter](https://github.com/adrianckc/MissedSignal-Public/blob/main/adapters.py). Each repository is self-contained. Versioned fixtures and local tests guard against drift.

## Outputs

- **Save case** and **Export findings** retain raw identifiers and potentially sensitive fields. Keep both outside Git. A SHA-256 input digest covers the parsed, sorted case. It cannot establish authenticity or chain of custody. The import digest covers the submitted UTF-8 text.
- **Reports** recomputes findings. Choose English or Hong Kong Traditional Chinese, UTC or HKT, and a full, executive or technical report. The scripted application is separate from the script-free masked HTML and PDF. Times and small counts may remain identifying. Check the output before sharing.
- CLI usage is `python app.py CASE.json`. Use `--language zh-HK --zone HKT --out review.html` for a new masked file, `--audience technical` for details, or `--out findings.json` for raw results. The CLI refuses to overwrite existing files.
- For direct PDF output install `python -m pip install -r requirements-pdf.txt`. Windows uses installed Edge. On Linux install the browser dependencies and a Traditional Chinese font, then `python -m playwright install --only-shell chromium`. See the [browser setup](https://playwright.dev/python/docs/browsers). If the renderer is unavailable, print the HTML instead.

## Optional on-device AI

The app works without AI. For explicit follow-up questions, start an existing local service with an installed model. This example uses [Ollama's compatible API](https://docs.ollama.com/api/openai-chat-completions) in a fresh PowerShell session.

```powershell
$env:SOC_LOCAL_MODEL = 'qwen3:1.7b'
$env:SOC_LOCAL_PORT = '11434'
python app.py
```

Another local provider must accept non-streaming, unauthenticated chat completions on `127.0.0.1`. The app disables HTTP proxy inheritance and redirects. Check your provider's model location, routing and logging before enabling it. A request uses fixed metric names and numeric values. A report can optionally ask the model to prioritize one existing check. Unknown output and unavailable models leave that selection empty. The model never writes report text, modifies inputs or determines a verdict. Free-text questions are advisory. Clear the two environment variables and restart to disable the integration.

## Checks

```sh
python -m unittest -v
npm ci --ignore-scripts
npm run build
python smoke.py
```

The browser test needs the optional PDF environment. It starts and stops its own loopback server and exercises both languages and multiple viewport sizes. Use `python smoke.py --refresh` only when deliberately refreshing synthetic screenshots and report fixtures. Review them before committing. The CI workflow compares the checked-in JS and CSS to a locked build.

`GET /health/live` and `GET /health/ready` verify process and sample readiness. `GET /schema` describes inputs. `POST /analyze` accepts a case. `POST /import` accepts `case` and `upload` with `target`, `profile`, text `data` and optional `mapping`, `settings`, `path` or `table`. `POST /reports/html` and `/reports/pdf` accept `case` and `options`. POST requests need `Content-Type: application/json` and `X-Local-Review: 1`. Keep the entire body under 4 MB. Browser requests must originate on the same loopback host and port.

## 香港使用提示

先用合成案例試行，再按右上角切換繁體中文和 HKT。匯入前先確認資料屬於同一授權範圍，核對來源時間及欄位。原始 JSON 保留敏感內容。分享前應檢查已遮蔽的中英文報告。預設毋須 AI，所有操作均不會改動外部系統。
