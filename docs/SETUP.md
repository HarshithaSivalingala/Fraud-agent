# Setup — accounts, credentials, and hosting

Everything in Sentinel runs **today** with no accounts (simulation mode). This
guide is for switching on the real integrations and meeting the hard submission
requirements. Do them in this order — the Arize test is first on purpose.

> **Golden rule:** prove the Arize connection on **day one**, even with a trivial
> test. If it doesn't connect, you need to know immediately — not on day five.

---

## 0. Prerequisites (10 min)

- **Python 3.10+** — check with `python3 --version`
- **Node.js 18+** — needed to run the Arize MCP server via `npx`
- **Git + a GitHub account**
- A terminal you're comfortable with

---

## 1. Arize AX — prove the connection FIRST (30–45 min)

Arize is the partner integration judges score, so confirm it early. You're on
**Arize AX** (the cloud platform). In AX the flow is: **instrument the decision
agent to log decisions → AX → read the leading signals back.** The AX "MCP"
servers (Tracing Assistant + Docs) are IDE helpers that make instrumentation
easy — they're not a data-query endpoint.

1. **Create an AX account** at **arize.com** and create a Space.
2. **Install the AX CLI and authenticate:**
   ```bash
   uv tool install arize-ax-cli      # or: pipx install arize-ax-cli
   ax profiles create                # interactive wizard (paste your API key)
   ax spaces list                    # note your Space name / id
   ax --version && ax profiles show  # verify
   ```
   Find your API key in the AX app under **Space settings**; the Space can be
   referenced by name or base64 id.
3. **Put the values in `.env`:**
   ```
   ARIZE_MODE=live
   ARIZE_API_KEY=...
   ARIZE_SPACE=my-workspace          # name or base64 id from `ax spaces list`
   ```
4. **Install the SDK** (arize 8.x sends data to AX as OpenTelemetry traces):
   ```bash
   pip install arize-otel
   ```
   The logging code is **already implemented** in `src/sentinel/adapters.py`
   (`ArizeMonitor`): it emits each decision as a span to AX (decision =
   approve/decline/escalate, plus score, confidence, and features category +
   amount). Nothing to write — just credentials.
5. **Note on `ARIZE_SPACE`:** the SDK needs the **Space ID** (the base64 form,
   e.g. `U3BhY2U6NzU0`), not the display name. Get it from `ax spaces list` or
   the URL `/spaces/{SPACE_ID}/...`, and put that in `.env`.
6. **Flip it live and verify** (logs one real test record to your space):
   ```
   ARIZE_MODE=live
   ```
   ```bash
   PYTHONPATH=src python -m sentinel.adapters --check-arize
   # expect: Arize: connected ✓  (model=sentinel-fraud-agent, test record: span emitted ...)
   ```
   Then open Arize AX → your space → project **sentinel-fraud-agent** to see the
   span land. (There's a short ingestion delay — give it a minute.)
7. **Run the loop** — `python run_demo.py --manual` now logs every decision to
   AX live while Gemini does the investigation.

> About reading data back: Arize has an ingestion delay, so the live loop reads
> its split-second signals in-memory from the same decisions it logs to AX (the
> real data still flows to your dashboard, where monitors fire). A real
> export-based read path is included as a commented example in `read_signals()`
> for offline/batch analysis.

📄 Arize AX docs: AI assistants & MCP setup, and the Python reference (links at
the bottom).

---

## 2. Google Cloud + Gemini 3 (45–60 min)

The agent must be built with **Gemini 3 on Google Cloud Agent Builder** — now
branded the **Gemini Enterprise Agent Platform** (the evolution of Vertex AI),
which fully supports **Gemini 3 Pro / 3.1 Flash**.

1. **Create a Google Cloud project** at console.cloud.google.com and
   **enable billing** (required — Gemini API calls are billed per token).
2. **Enable the APIs:** Vertex AI / Gemini Enterprise Agent Platform API, and
   Agent Builder. Search "Vertex AI API" in the console and click **Enable**.
3. **Auth for local dev** — install the gcloud CLI, then:
   ```bash
   gcloud auth application-default login
   ```
   (Or create a **service account** with the *Vertex AI User* role, download its
   JSON key, and point `GOOGLE_APPLICATION_CREDENTIALS` at it.)
4. **Choose your build path** (this is the doc's open decision):
   - **Code-first (ADK / Python SDK)** — what this repo is set up for. More
     control over the *visible* investigation reasoning, which the demo needs.
   - **Low-code (Agent Studio)** — faster to stand up. Fine if you'd rather
     click than code.
   This repo uses the **Python SDK path**; the recommendation stands.
5. **Put the values in `.env`:**
   ```
   GEMINI_MODE=live
   GCP_PROJECT=your-project-id
   GCP_LOCATION=us-central1
   GOOGLE_APPLICATION_CREDENTIALS=/path/to/key.json   # if using a service account
   ```
6. **Install the SDK** (the supported path — the old vertexai SDK drops Gemini
   after June 2026):
   ```bash
   pip install google-genai
   ```
   The real Gemini call is **already implemented** in
   `src/sentinel/adapters.py` (`GeminiInvestigator`) using
   `genai.Client(vertexai=True, ...)` and `gemini-3-flash-preview`. Nothing to
   write — just credentials.
7. **Verify (makes one tiny real call, ≈0.01¢):**
   ```bash
   PYTHONPATH=src python -m sentinel.adapters --check-gemini
   # expect: Gemini: connected ✓  (model=gemini-3-flash-preview, replied: 'ok')
   ```
   If you get a *model not found* error, the preview model is served from the
   `global` endpoint — set `GCP_LOCATION=global` in `.env` and retry.

> Note: `.env` is loaded automatically — no need to `export` anything.

### Cost — it's tiny by design

Gemini is called **only at the investigation step — once per drift event, never
per transaction** (all scoring is plain Python). So a full demo run hits Gemini
~1–3 times.

- **Gemini 3 Pro** (Vertex, standard context): ~$2 / 1M input, $12 / 1M output.
  One investigation ≈ 2K in + 0.5K out ≈ **$0.01**. A whole demo ≈ **1–3¢**.
- **Use `gemini-3-flash`** (the default `GEMINI_MODEL`) — much cheaper than Pro,
  plenty for this short structured reasoning.
- **`GEMINI_MAX_CALLS=5`** caps live API calls per run — a hard ceiling so a
  runaway loop can't rack up spend.
- **Record the demo video from the HTML sim** (`web/index.html`, zero cost).
  Only flip `GEMINI_MODE=live` for a verification run / live judging.
- New Google Cloud accounts get **$300 free credit over 90 days** — far more than
  this project will ever use. Set a **Billing budget alert** at e.g. $5 for peace
  of mind (Billing → Budgets & alerts).

---

## 3. Public GitHub repo + license (15 min) — HARD REQUIREMENT

1. Create a **public** repo on GitHub.
2. Push this project:
   ```bash
   cd sentinel-fraud-agent
   git init && git add . && git commit -m "Sentinel: self-governing fraud-decision agent"
   git branch -M main
   git remote add origin https://github.com/<you>/sentinel-fraud-agent.git
   git push -u origin main
   ```
3. The `LICENSE` file (MIT) is already included. Confirm GitHub shows **"MIT
   License"** in the repo's **About** panel — judges check this. If it doesn't
   appear, click the gear next to *About* and it should auto-detect.

---

## 4. Host the live URL (15–20 min) — HARD REQUIREMENT

The visual demo (`web/index.html`) is a single static file, so hosting is free
and instant. Pick one:

- **GitHub Pages** — Repo → **Settings → Pages** → deploy from `main`,
  `/` (root). Then move/copy `web/index.html` to the repo root *or* set the
  Pages source folder. URL: `https://<you>.github.io/sentinel-fraud-agent/`.
- **Netlify Drop** — drag the `web/` folder onto **app.netlify.com/drop**. Instant URL.
- **Vercel** — `vercel` in the project; set output to `web/`.

Paste the final URL into the README (`Live demo:`) and the Devpost form.

---

## 5. Final `.env` sanity check

```bash
PYTHONPATH=src python -m sentinel.adapters --check-arize --check-gemini
# expect: Arize: connected ✓   Gemini: connected ✓
python run_demo.py --manual    # full loop with you approving
```

---

## 6. Real data + a real trained model (the "make it real" upgrade)

Swaps the made-up transactions for a real public fraud dataset and the simple
judge for an actual trained classifier. The loop, Arize, and Gemini are
unchanged — only the data and the decision-maker become real.

1. **Download the dataset** (free Kaggle account):
   https://www.kaggle.com/datasets/kartik2112/fraud-detection — unzip and put
   `fraudTrain.csv` + `fraudTest.csv` in a `./data/` folder in the project.
2. **Install ML deps:**
   ```bash
   pip install scikit-learn joblib pandas
   ```
3. **Train the model** (seconds — produces `model.joblib`):
   ```bash
   python train_model.py
   ```
   It prints precision/recall/ROC-AUC on the held-out test file so you can quote
   real numbers in your demo.
4. **Run the loop on real data + real model:**
   ```bash
   python run_real.py --manual
   ```
   Real transactions stream in, a real attack surge is injected in one category,
   the trained model's decline rate climbs, the monitor catches it, Gemini
   diagnoses it, you approve, it recovers.

**Calibration:** real models behave differently from the stub, so the alarm
thresholds may need a nudge. Do one quick dry run, watch the *normal* decline
rate before the attack, then tune with flags:
```bash
python run_real.py --escalate 0.5 --decline 0.8 --detect 0.16 --recovery 0.10
```
- `--escalate` / `--decline`: fraud-probability cutoffs the model uses.
- `--detect`: decline rate that trips the alarm (set above your normal baseline).
- `--recovery`: decline rate that confirms recovery (set near your normal baseline).
Other useful flags: `--attack-category shopping_net`, `--drift-at 12`, `--speed`.

---

## What needs YOU (can't be automated)

- Creating the **Arize** and **Google Cloud** accounts (identity + billing).
- Approving GCP billing and any spend.
- The actual `git push` to your GitHub account.
- Recording the demo video (see `DEMO_SCRIPT.md`).

Everything else — the loop, the demo surface, the adapters, the docs — is built.

---

## Reference links

- Arize AX — AI assistants & MCP: https://arize.com/docs/ax/set-up-with-ai-assistants
- Arize AX — Python reference: https://arize.com/docs/ax/resources/api-reference/python-reference
- Arize AX — paste-and-go instrumentation prompt: https://arize.com/docs/PROMPT.md
- Gemini Enterprise Agent Platform (Vertex AI): https://cloud.google.com/products/gemini-enterprise-agent-platform
- Building agents (codelab): https://codelabs.developers.google.com/devsite/codelabs/building-ai-agents-vertexai
- ADK agent samples: https://github.com/Google-Cloud-AI/agent-platform
