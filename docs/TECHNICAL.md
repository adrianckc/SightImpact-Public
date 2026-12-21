# SightImpact technical guide

[Overview](../README.md) · [繁體中文](../README.zh-HK.md) · [Portfolio](https://github.com/adrianckc/SOC-Investigation-Portfolio)

## Which detections would a cheaper logging plan lose?

Select Retire endpoint logs. Compare the missing rule paths with the baseline. Try the lowest-cost search with critical coverage protected, then test a shorter retention period for Identity.

The scenario saves HK$6,903.20 per month in synthetic costs. Five of eleven asset–technique pairs lose coverage, including two critical pairs. Data availability alone cannot establish that a detection fires.

## Scope and data flow

This is an independent offline simulation using synthetic data for **IBM QRadar · Microsoft Sentinel · Splunk · Elastic**. The names identify export formats. The tests use no customer logs, vendor credentials, live queries or control actions. They establish the results of the included fixtures only.

1. The React and TypeScript client sends a local request to `app.py`. The [checked-in interface](../static/) runs without Node at runtime.
2. `POST /import` accepts a case and an upload object. The deployment check recreates the `sources` data from the four export shapes, checks the row count and compares the resulting metrics. The four fixtures use QRadar `events`, Sentinel `tables`, Splunk `results` and Elastic `hits.hits` envelopes.
3. `engine.py` compares field requirements, retention and collection assumptions with each available source. `yaml_reader.py` reads a constrained Sigma subset. Test a remaining rule path in MissedSignal.
4. `reporting.py` prepares English and Traditional Chinese reports. Review the underlying evidence and scope before acting on a result.

## Docker Compose

Use Linux containers and Compose v2 with `--wait`. The initial build downloads the pinned Python base image, packages, Chromium headless shell and CJK fonts. The examples run offline once built. The model service is optional.

```sh
git clone https://github.com/adrianckc/SightImpact-Public.git
cd SightImpact-Public
docker compose config --quiet
docker compose up --build --wait --wait-timeout 120
```

Open [http://127.0.0.1:8769](http://127.0.0.1:8769). For the eight-tool dashboard, launch [ClosureLens](https://github.com/adrianckc/ClosureLens-Public) and open `/workflow`. It can also run this analysis on its own.

The default host binding is `127.0.0.1:8769`. The container runs as UID 10001 with a read-only root filesystem, temporary space in `/tmp`, all Linux capabilities dropped and privilege escalation disabled. The [build allowlist](../.dockerignore) limits the files sent to the builder. The service is intended for one local user. Keep it off shared networks.

For a port conflict, set `SIGHTIMPACT_PORT` to a free local port before starting Compose. Use the same port for the browser and verification command. Stop the app with `docker compose down`. Downloaded reports and browser data can remain on your machine after shutdown.

## Python and the first case

Use a Python 3.12 virtual environment in the checkout. Activate it before the following commands. The second command prints the findings as JSON. The third starts the browser workspace. Stop it with Ctrl+C.

```sh
python -m pip install -r requirements.txt
python app.py "examples/01 Retire endpoint logs.json"
python app.py
```

The fixture is [examples/01 Retire endpoint logs.json](../examples/01%20Retire%20endpoint%20logs.json). Use `GET /examples` to list cases, `GET /schema` for field types and `GET /health/ready` for readiness. Send local POST requests as JSON with `X-Local-Review: 1`. `POST /analyze` accepts the case itself. `POST /reports/html` and `POST /reports/pdf` accept `case` and `options`, with `language` set to `en` or `zh-HK` and `masked` set to `true`. PDF generation in a Python environment requires the browser dependencies below.

## Verification

With the default Compose service running and the Python requirements installed, run `python verify_deployment.py --port 8769 --pdf` from the checkout. It checks readiness, synthetic replays, the default AI setting and both HTML and PDF languages. The command targets loopback only.

For a full development check, use Python 3.12 and Node.js 22. On Linux, install Chromium's system dependencies as needed. On Windows the existing browser tests select Microsoft Edge. The following steps run from the checkout.

```sh
python -m unittest -v
npm ci --ignore-scripts
npm run build
python -m pip install -r requirements-pdf.txt
python -m playwright install --only-shell chromium
python smoke.py
```

See the [runbook](../RUNBOOK.md) for import details, evidence handling and local operation.

## Optional local AI

All analysis, tests and example reports work with AI off. To opt in with a local Python process, first install a compatible model in a local Ollama or other loopback server supporting `/v1/chat/completions`. Substitute its actual name in a fresh PowerShell window. A model can suggest review questions. The engine produces the findings independently.

```powershell
$env:SOC_LOCAL_MODEL = 'your-installed-local-model'
$env:SOC_LOCAL_PORT = '11434'
python app.py
```

Close that shell and restart without `SOC_LOCAL_MODEL` to return to the default. For an isolated Compose model, see [compose.ollama.yaml](../compose.ollama.yaml). Set `SIGHTIMPACT_MODEL` and supply both Compose files with `-f compose.yaml -f compose.ollama.yaml`. The model must be available in that service's own volume. The default build does not fetch model weights. Check local model settings and use synthetic data only.

## Privacy and license

Keep raw cases, browser exports and credentials out of Git, public issues and screenshots. A masked report may still contain context. Review every report before sharing.

[Adrian Choy (@adrianckc)](https://github.com/adrianckc) provides the original work under [PolyForm Noncommercial 1.0.0](../LICENSE). Use, modification and sharing are subject to the [license terms](https://polyformproject.org/licenses/noncommercial/1.0.0). When redistributing, pass along the terms or their URL and the [required notice](../NOTICE). Contact the author separately about commercial use. [Third-party notices](../THIRD_PARTY_NOTICES.md) apply to their respective materials.
