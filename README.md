# PerfSight AI

A hackathon-born toolkit for performance testing, browser QA and evidence-based reporting, built with FastAPI, React, TypeScript and Playwright.

PerfSight helps a tester move from a scenario or existing test output to an inspectable result. Coupon validation is one browser-QA use case, not the purpose of the entire platform. This is a local development prototype, not a universal autonomous tester or production-hosted service.

## Features and uses

| Area | Use | Boundary |
| --- | --- | --- |
| Performance workflow | Describe traffic, generate/refine scripts, run tests and inspect live metrics | Install a real engine. Missing tools can trigger simulation, which is not measured performance. |
| Analysis and reports | Inspect KPIs, anomalies, comparisons and suggested explanations | Model-generated root-cause suggestions need verification. |
| AI QA Agent | Execute browser scenarios with screenshots, step history and tester-input pauses | General-site navigation is experimental. Authentication, bot protection and site changes can block it. |
| Browser QA | Check URLs, browser diagnostics, links and screenshots | Console errors alone do not prove a user flow failed. |
| Coupon validation | Compare advertised terms with retailer responses and measured savings | Repeat-tested on selected cases across two stores; see [validation scope](docs/validation.md). |
| JMeter tools | Correlate dynamic values in JMX/HAR and review JMX plans | Review generated extractors and scripts. |
| Traffic to script | Analyze uploaded traffic and generate a starting script | Remove credentials and personal data before uploading. |
| Result import | Analyze JTL, k6 JSON and CSV test outputs | Conclusions depend on the quality of imported data. |
| Integrations / CLI | Trigger workflows and inspect development gates | Prototype interfaces, not a managed CI service. |

## Clone or import

```sh
git clone https://github.com/Pasha2308/PerfSight-AI.git
cd PerfSight-AI
```

Alternatively choose GitHub **Code > Download ZIP**, extract it, and open the folder in VS Code or another editor. No shared developer password, database or private API key is required.

## Local setup

Use **Python 3.11**, **Node.js 22.12+**, npm and Git. The pinned scientific dependencies are not intended for the newest Python versions. Chromium requires an initial download.

### Backend: Windows PowerShell

From the repository root:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe -m playwright install chromium
Copy-Item backend/.env.example backend/.env
cd backend
..\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

### Backend: macOS / Linux

```sh
python3.11 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
.venv/bin/python -m playwright install chromium
cp backend/.env.example backend/.env
cd backend
../.venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

If browser system libraries are missing on Linux, run `../.venv/bin/python -m playwright install --with-deps chromium` from `backend` (system package installation may require administrator privileges).

Start the backend from `backend`: SQLite currently uses a relative `perfsight.db` path. Tables are created on startup. Health: <http://127.0.0.1:8000/api/health>. API reference: <http://127.0.0.1:8000/docs>.

### Frontend: second terminal

From the repository root:

```sh
cd frontend
npm ci
npm run dev -- --host 127.0.0.1
```

Open <http://127.0.0.1:5173> and register your own local account. Developer accounts and saved runs are not included. The frontend currently calls `http://localhost:8000`, so run both processes on the same computer. Other ports/remote deployment require updating the client URL and backend CORS origins.

## Using each workflow

### Basic browser checks

Open **JMeter Tools & Import > Browser QA**, enter a URL you are authorized to test and inspect the output. No model key is needed. This is a simple first installation check.

### General AI QA

Open **JMeter Tools & Import > AI QA Agent** and configure your own provider/key/model in **AI Settings**. Choose a model available to your provider account. Use a bounded scenario with an actual target URL, for example:

> Open my test application's product listing. Open one product and verify its name and price. Add it to the cart and verify quantity. Capture evidence and stop. If sign-in is required, pause for the tester. Do not purchase anything.

Observe the steps and screenshots. Supply required input through the run's input form or quit. Never put passwords or OTPs into the scenario. General AI QA is experimental; successful clicks do not establish that every assertion passed.

### Coupon transactions

In AI QA Agent, choose **Two-store coupon test**, **Beardo coupons** or **mCaffeine coupons**. Recognized supported-store transactions need no model key. They follow source > retailer > product > fresh cart > coupon response > measured savings > checkout > report. Other scenarios may use the general model planner.

Sites can change and tester phone/OTP input may be required. The demonstrated stopping point is **checkout delivery-address entry**, not payment readiness. Do not enter an address, register, order or pay for this example. The report provides CSV, HTML, a factual observation-based summary and a ZIP of linked evidence when generated. See [exact tested scope](docs/validation.md).

### Performance tests

Choose **New Performance Test**, configure an authorized target, describe traffic and duration, inspect the generated script, and run. Install k6 on PATH for real k6 runs, or Java and Apache JMeter for JMeter (`JMETER_PATH` can point to the executable). Check engine availability and backend output: if `SimulationExecutor` is used, metrics are demo data, not performance measurements. Never load-test a third-party retailer without authorization.

The analysis view provides KPIs, anomalies, report/chat and comparisons. Verify model suggestions against actual metrics before acting. The latest repeated live validation focused on browser transactions; inherited load/integration features have not all been requalified as a release.

### Tools and imports

Under **JMeter Tools & Import**, select JMeter Correlator, JMX Optimizer, Traffic to Script, or Import Results. Upload a redacted JMX/HAR, traffic file, JTL, k6 JSON or CSV as appropriate. Inspect generated scripts and recommendations before use. CI/CD and observability panels expose prototype integration workflows; `backend/cli.py` provides an additional command-line entry point.

## Configuration and storage

Copy `backend/.env.example` and fill only the provider settings you use. General planning, script generation and AI analysis need provider access. Supported coupon mode and basic browser checks do not. UI settings are stored locally; do not share your keys. Model identifiers in code are examples, not guaranteed current provider availability.

- `backend/perfsight.db`: local accounts and performance records.
- `backend/artifacts/ai-qa/<run-id>/`: browser reports, screenshots and exports.
- `backend/artifacts/browser-qa/`: basic browser evidence.
- Environments, databases, generated evidence and personal application drafts are excluded from Git.
- Localhost links only work on your computer. Share an exported ZIP or separately host reviewed, redacted evidence.

Run locally. Some execution/artifact endpoints are not protected for a public multi-user deployment; the sign-in screen is not a complete production security boundary.

## Code map

```text
backend/main.py                 API routes and startup
backend/agents/                 Model routing, scenario/script generation, analysis
backend/executors/              Load engines and simulation fallback
backend/ml/                     KPI, anomaly and correlation helpers
backend/browser_qa.py           Basic URL/browser checks
backend/browser_agent.py        Browser lifecycle, planner, input pauses, evidence
backend/coupon_store_runner.py  Bounded retailer transactions
backend/coupon_inventory.py     Offer discovery and identity
backend/coupon_validation.py    Browser controls and coupon observations
backend/qa_workflow.py          Stages, terms and verification state
backend/coupon_audit.py         Audit classification
backend/coupon_report.py        Structured summary, CSV and HTML
backend/coupon_bundle.py        Portable evidence exports
backend/coupon_release_check.py Independent-run checks and packaging
backend/cli.py / mcp_server.py  Integration entry points
frontend/src/App.tsx            App shell and performance workflow
frontend/src/components/       QA, reports, traffic and integration panels
demo_generator/                Optional demo assets, not the QA engine
```

## Development checks

From `backend`, with your virtual environment active:

```sh
python -m unittest test_coupon_validation test_browser_agent_reliability test_coupon_inventory test_coupon_audit test_coupon_batch test_coupon_store_runner test_coupon_report test_coupon_release_check
```

Some fixtures launch local Chromium. Fixtures do not prove live retailer coverage. Older integration scripts can require a running backend, seeded demo accounts, model access or installed load tools; do not treat them as isolated tests.

From `frontend`, run `npm run build`. To package and check two completed local supported-store batches, from `backend` run:

```sh
python coupon_release_check.py FIRST_RUN_ID SECOND_RUN_ID
```

The checker requires independent runs and source/cart/response/checkout evidence; a completed label alone is insufficient.

See [contributing and troubleshooting](docs/contributing.md). Existing Docker and startup/demo scripts are retained development material; manual setup above is the recommended path. Docker images are not release-qualified.

## Origin and licensing

Originally a hackathon performance-testing project, later extended with browser QA and evidence-driven validation. AI coding assistance was used. Time savings have not been benchmarked. No standalone license file is included; do not infer an MIT license from earlier README wording. Licensing needs an explicit owner decision.
