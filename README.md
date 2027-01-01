# SightImpact · v1.1.0

[繁體中文](README.zh-HK.md) · [Technical guide](docs/TECHNICAL.md) · [All eight tools](https://github.com/adrianckc/SOC-Investigation-Portfolio) · [License](LICENSE)

**SightImpact shows which alerts could be missed if logs are deleted sooner.**<br>
指出提早刪除日誌可能令哪些警報無法觸發。

Would seven days of logs cover every critical system?

**[Try online](https://adrianchoy.xyz/sightimpact#try-case)** · [Sample report (ZIP)](https://adrianchoy.xyz/assets/SightImpact-zh-HK.zip)

The ZIP contains a separate v1.1.0 scenario in Traditional Chinese. Unzip it and open the HTML in a browser.

**Offline simulation · 離線模擬**　IBM QRadar · Microsoft Sentinel · Splunk · Elastic<br>
Synthetic exports only. No live SIEM connection or model is required.

## Which detections would a cheaper logging plan lose?

Run `docker compose up --build --wait --wait-timeout 120` in this checkout. Open [SightImpact](http://127.0.0.1:8769) and select **01 Retire endpoint logs**. For the eight-tool dashboard, launch [ClosureLens](https://github.com/adrianckc/ClosureLens-Public) and open `/workflow`. It can also run this analysis on its own.

Select Retire endpoint logs. Compare the missing rule paths with the baseline. Try the lowest-cost search with critical coverage protected, then test a shorter retention period for Identity.

**Expected result**

The scenario saves HK$6,903.20 per month in synthetic costs. Five of eleven asset–technique pairs lose coverage, including two critical pairs. Data availability alone cannot establish that a detection fires.

[Run the tests and check both report languages](docs/TECHNICAL.md#verification) · [View the example](examples/01%20Retire%20endpoint%20logs.json)

By [Adrian Choy (@adrianckc)](https://github.com/adrianckc) · [PolyForm Noncommercial 1.0.0](LICENSE) · [Required notice](NOTICE) · [Third-party terms](THIRD_PARTY_NOTICES.md)<br>
For commercial use, contact the author separately. 商業用途請先與作者另議。

---

Estimate the monthly cost and detection consequences of changing telemetry. Compare field availability, asset reach, retention and collection rates before proposing a cut.

## Eight-tool SOC workflow

**Optional AI-agent integration:** [SOC MCP Hub v1.0.0 setup](https://github.com/adrianckc/ClosureLens-Public/blob/soc-mcp-v1.0.0/soc_mcp/README.md) provides eight read-only tools for pinned standalone ExposureLedger, BlockImpact, SightImpact and QueueTwin synthetic demonstrations via local stdio. This separate capability does not change the application, connect to live systems or authorize operational actions.

Follow an exact, unique rule ID into the MissedSignal replay. Preview changes to retention and sampling, inspect lost rule–asset pairs and ask ShiftTrace to follow up. The scenario does not change the stored rule or the SIEM.

Open **SOC workflow · Export this stage**. Check the parent investigation ID, tenant and subject. Confirm and download the stage. In [ClosureLens](https://github.com/adrianckc/ClosureLens-Public/blob/main/EIGHT_TOOLS.md), open [Analyses → Link files](http://127.0.0.1:8766/workflow), preview and apply. **Reports → Analysis files → Case** returns a native input you can reopen here. English and Hong Kong Traditional Chinese reports work with AI off.

**香港繁體中文**　可用完全相符且唯一的規則編號返回 MissedSignal 重播。調整保留日數和收集比例後，先預覽失去覆蓋的規則與資產配對，再決定是否交更跟進。試算不會改動規則或 SIEM。 在「SOC 調查流程 · 匯出此階段」核對主個案編號、租戶和調查對象，再到統一總覽的「專項分析 → 連結檔案」預覽。原始 JSON 含未遮蔽資料，請妥善保管。

`POST /workflow/stage` accepts the original case as the JSON string `document` with `tenant`, `subject`, `investigation_id` and `confirmed: true`. The `soc-study/v1` packet preserves the native case ID. Verify the scope and origin independently. This unmasked file contains a checksum without a signature.

**Sample reports · v1.1.0 · HKT**

[English PDF](samples/SightImpact-en.pdf) · [繁體中文 PDF](samples/SightImpact-zh-HK.pdf) · [English HTML](samples/SightImpact-en.html) · [繁體中文 HTML](samples/SightImpact-zh-HK.html) · [Mobile screenshot · v1.0.0](samples/mobile.png)

![Interactive exercise](preview.png)

## Run the example

Use Python 3.12+ on a trusted workstation. The React build and synthetic cases are included. Local AI is optional and disabled by default. No vendor connection or account is needed.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python app.py
```

Open [the local workspace](http://127.0.0.1:8769). On Windows use **Start.cmd** after setup. On Linux and macOS use `.venv/bin/python`. Keep the service on loopback. Save edited cases before changing examples.

## Try the decision

**Retire endpoint logs** removes a synthetic source. The proposed monthly spend falls from HK$9,826.80 to HK$2,923.60. Five of eleven asset–technique pairs disappear, two on the critical asset. The firewall still covers the outbound activity example. Inspect **Unavailable rule paths** to see why remote access fails.

Choose **Try lowest cost**. With a 90% floor and all current critical pairs protected, 34 of 72 plans qualify. The cheapest in this menu costs HK$3,293.62 per month and preserves 10 of 11 pairs. Inspect BackupEDR, then restore the baseline. Select Identity and shorten retention to seven days. Compare the impact to the tiny saving. The rates and volumes are synthetic.

從「停用端點日誌」開始，選擇「只顯示失去的配對」。試用最低成本方案後，關鍵缺口由兩個變成零。剩餘缺口位於 Lab。保留門檻是已覆蓋配對的比例，新增的其他配對無法抵銷失去的覆蓋。

## Rule import and dependency model

- In **SIEM import** bring in a scoped inventory of sources. `time` is the measurement instant, `daily_mb` is unsampled decimal MB per day. `fields` and `assets` accept lists. Use integer rates in HK cents. Map the input clock to your measurement column.
- In **Import a Sigma or Sentinel rule** paste [a Sigma example](rules/process.yml) or [a Sentinel resource](rules/identity.json), verify the assets, and review the inferred path. `POST /rule-preview` takes `case`, `kind`, `text` and `assets`. The proposal stores only the normalized dependencies.
- The [Sigma](https://sigmahq.io/sigma-specification/specification/sigma-rules-specification.html) reader accepts one bounded YAML document, one flat `selection` and `condition: selection`, simple field modifiers, technique tags, ID, title and a unique logsource mapping. Tags, aliases and duplicate YAML keys are refused by the [bounded reader](yaml_reader.py) derived from [MissedSignal](https://github.com/adrianckc/MissedSignal-Public/blob/main/sigma_rules.py). Sigma imports assume one day of data and 100% collection.
- A [Sentinel Scheduled resource](https://learn.microsoft.com/en-us/azure/templates/microsoft.securityinsights/alertrules) must be enabled with resolved values. The supported subset reads a single table, simple `where` comparisons against a quoted string or integer and an optional final `project` of plain columns. Use `P…D`, `PT…H` or `PT…M`. Lookback rounds up to whole days. Neither importer executes a query or certifies rule validity. Use the case editor to model joins, aliases, enrichments or multiple independent paths.
- Each rule names assets, technique IDs and alternative paths. All requirements on a path must pass for the same asset. One available path suffices. A capability is a unique asset–technique pair with at least one available rule. Initial gaps are shown separately. Technique IDs are analyst-provided labels, without a bundled catalog or inferred technique mapping.

## Cost and search

For each enabled source use `GB/day = daily_mb × sample / 100000` and `monthly cents = fixed_cents + round(GB/day × (30 × ingest_cents + days × storage_cents))`. Rounding is half up per source. A zero rate disables a source and its modeled fixed charge. Storage assumes steady state. The model omits tier discounts, minimum commitments, migrations and retrieval fees.

The exact search considers current, proposed and menu choices per source. It collapses equivalent disabled choices. It preserves every covered pair on critical assets and at least the ceiling of the configured baseline percentage overall. Ties favor more baseline coverage and fewer source changes. The engine refuses menus over 20,000 combinations or three million pair checks. A separate test enumerates options using decimal pricing and direct rule evaluation.

A rule's collection threshold is an engineering assumption. A passing path establishes structural availability only. Verify actual detection outcomes with replay, for example in [MissedSignal](https://github.com/adrianckc/MissedSignal-Public), before changing collection or retention.

## Reproduce and review

```sh
python app.py "examples/01 Retire endpoint logs.json"
python -m unittest -v
```

The CLI examples use the environment with dependencies installed. See the [runbook](RUNBOOK.md) for all twelve SIEM presets, custom mappings, the API, masked reports, optional PDF setup, Ollama or another loopback model, and browser checks. Raw JSON and imported cases may contain sensitive values. Keep them outside Git. Reports use scoped aliases and omit user-entered text. Review times, counts and assumptions before sharing.

The tests exercise synthetic exports, including QRadar, Sentinel and Splunk, through import and re-analysis. Confirm field semantics, export completeness and scope independently. This is a single-user local lab.


### Optional Rust optimizer

The original Python backend remains the default. See the [native optimizer guide](docs/NATIVE_OPTIMIZER.md) for local source build, explicit opt-in, verification and rollback. [Changelog](CHANGELOG.md).

The PDF and HTML reports use v1.1.0. The mobile screenshot shows the earlier v1.0.0 interface.
