# Sentinel — Self-Governing Fraud-Decision Agent

Sentinel is a guardian system that supervises a fraud-detection model. It watches
the model's decisions in real time, detects when its behavior drifts, uses an LLM
to diagnose the cause, recommends a fix, and applies it only after a human
approves.

The problem it addresses: a fraud model that works today silently degrades over
time, and you usually don't find out until chargebacks arrive weeks later.
Sentinel watches the model's *behavior* (not the delayed ground truth) so problems
are caught in minutes, not weeks.

## How it works

```
Transactions → Decision model → Arize (observability)
                                   │
                                   ▼
                 Monitor → Detect → Investigate (Gemini) → Recommend
                                                              │
                                              Human approval ─┘ → Apply fix → Recover
```

1. **Decision model** scores each transaction: approve, escalate, or decline.
2. **Arize** receives every decision (observability layer).
3. **Monitor** tracks a leading signal — the decline rate — and trips when it
   leaves the normal band.
4. **Investigate** — Gemini reasons over the evidence and decides whether this is
   a targeted attack or broad model drift.
5. **Recommend** — proposes a concrete threshold change with a predicted effect.
6. **Human approval** — nothing changes until a person approves.
7. **Apply & recover** — the fix is applied and the decline rate returns to normal.

## Components

| Path | Purpose |
|------|---------|
| `src/sentinel/decision_agent.py` | Simple rule-based decision model (no-data fallback) |
| `src/sentinel/model.py` | Trained scikit-learn fraud model (`RealModelAgent`) |
| `src/sentinel/dataset.py` | Loads and streams the real transaction dataset |
| `src/sentinel/adapters.py` | Arize (logging) and Gemini (investigation) integrations |
| `src/sentinel/guardian.py` | The guardian loop: monitor → detect → investigate → recommend → approve → act |
| `train_model.py` | Trains the fraud model from the dataset |
| `server.py` + `web/live.html` | Web UI driven by the live backend |
| `run_demo.py` / `run_real.py` | Terminal runners (synthetic / real data) |

## Quick start

Runs with no accounts (synthetic data, simulated integrations):

```bash
pip install flask
python server.py          # open http://localhost:8000, click "Start live run"
```

Or in the terminal:

```bash
python run_demo.py --manual
```

## Run on real data with a trained model

1. Download the dataset and place `fraudTrain.csv` + `fraudTest.csv` in `./data/`:
   https://www.kaggle.com/datasets/kartik2112/fraud-detection
2. Install dependencies and train:
   ```bash
   pip install scikit-learn joblib pandas flask
   python train_model.py
   ```
3. Run the loop on real data:
   ```bash
   python run_real.py --manual      # terminal
   python server.py                 # web UI (auto-detects the trained model)
   ```

## Live integrations (optional)

Set these in a `.env` file to use the real services instead of simulation:

```
ARIZE_MODE=live
ARIZE_API_KEY=...
ARIZE_SPACE=...            # space id from `ax spaces list`

GEMINI_MODE=live
GCP_PROJECT=...
GCP_LOCATION=global
GEMINI_MODEL=gemini-3-flash-preview
```

```bash
pip install arize-otel google-genai
PYTHONPATH=src python -m sentinel.adapters --check-arize --check-gemini
```

Full setup instructions: [`docs/SETUP.md`](docs/SETUP.md).

## Configuration

`run_real.py` accepts flags to calibrate to your trained model:

```
--escalate   fraud probability to escalate    (default 0.50)
--decline    fraud probability to decline     (default 0.80)
--detect     decline rate that trips the alarm (default 0.16)
--recovery   decline rate that confirms recovery (default 0.10)
```

## License

MIT — see [`LICENSE`](LICENSE).
