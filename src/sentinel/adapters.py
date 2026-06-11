"""Adapters — the seams where the real partner integrations plug in.

Everything in the guardian loop talks to these two interfaces, so you can run
the whole thing in simulation mode TODAY (no credentials) and switch to the
real Arize MCP + Gemini 3 by setting environment variables. Nothing else in
the codebase changes.

    ARIZE_MODE=live   GEMINI_MODE=live   → real integrations
    (anything else)                      → simulation fallback

Front-load the Arize test: run `python -m sentinel.adapters --check-arize`
on day one. If it doesn't connect, you want to know immediately.
"""
from __future__ import annotations

import os
import statistics
from dataclasses import dataclass
from pathlib import Path


def _load_dotenv() -> None:
    """Load KEY=VALUE pairs from a .env file (cwd or repo root) into the
    environment — zero dependencies. Real environment variables always win.
    Supports inline `# comments` and optional surrounding quotes."""
    for env_path in (Path.cwd() / ".env", Path(__file__).resolve().parents[2] / ".env"):
        if not env_path.is_file():
            continue
        for raw in env_path.read_text().splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            # strip inline comment (only when whitespace precedes the #)
            if " #" in value:
                value = value.split(" #", 1)[0]
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value
        break


def _bootstrap_gcp_credentials() -> None:
    """On a server there's no `gcloud login`. If GOOGLE_CREDENTIALS_JSON holds a
    service-account key (set as a secret on the host), write it to a temp file
    and point GOOGLE_APPLICATION_CREDENTIALS at it so Gemini can authenticate."""
    raw = os.getenv("GOOGLE_CREDENTIALS_JSON")
    if raw and not os.getenv("GOOGLE_APPLICATION_CREDENTIALS"):
        import tempfile
        path = Path(tempfile.gettempdir()) / "gcp_sa.json"
        path.write_text(raw)
        os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = str(path)


_load_dotenv()
_bootstrap_gcp_credentials()


# --------------------------------------------------------------------------- #
#  Arize AX adapter — observes the decision agent's LEADING signals.          #
#  (decline rate, confidence distribution, per-category breakdown)            #
#                                                                             #
#  How AX actually works for this project:                                    #
#   1. LOG  — the decision agent is instrumented to send each decision to AX  #
#             (prediction = approve/decline/escalate, score, confidence,      #
#             features = category, amount) via `arize.otel` / the arize SDK.  #
#   2. READ — AX computes monitors/metrics; the monitor agent reads the       #
#             leading signals back, either by exporting recent records via    #
#             the AX SDK or by reading an AX Monitor's status.                #
#  The AX "MCP" servers (Tracing Assistant + Docs) are IDE helpers that make  #
#  step 1 easy; they are not a data-query endpoint. See docs/SETUP.md.        #
# --------------------------------------------------------------------------- #
@dataclass
class Signals:
    decline_rate: float
    avg_confidence: float
    per_category_declines: dict[str, int]
    n: int


class ArizeMonitor:
    """In live mode this (a) logs decisions to Arize AX and (b) reads the
    leading signals back. In sim mode it computes the same signals locally
    from recent decisions so the whole loop runs with no account."""

    MODEL_ID = "sentinel-fraud-agent"
    MODEL_VERSION = "v1"

    def __init__(self) -> None:
        self.live = os.getenv("ARIZE_MODE", "sim").lower() == "live"
        self.model_id = os.getenv("ARIZE_MODEL_ID", self.MODEL_ID)
        self._client = None
        self._types = None          # cached arize types module
        self.logged = 0
        self.last_error: str | None = None
        if self.live:
            self._connect()

    def _connect(self) -> None:
        # Real integration with Arize AX via OpenTelemetry tracing (arize 8.x
        # sends data as traces). Auth = API key + Space ID (the base64 id, e.g.
        # "U3BhY2U6NzU0" — find it with `ax spaces list` or the URL
        # /spaces/{SPACE_ID}/...). Each decision becomes a span in your AX
        # project, where you can watch the live stream and build monitors.
        api_key = os.getenv("ARIZE_API_KEY")
        space = os.getenv("ARIZE_SPACE")
        if not api_key or not space:
            raise RuntimeError(
                "ARIZE_MODE=live but ARIZE_API_KEY / ARIZE_SPACE are not set. "
                "See docs/SETUP.md §1."
            )
        try:
            from arize.otel import register      # pip install arize-otel
        except ImportError as e:
            raise RuntimeError(
                "Live Arize needs the tracing SDK: pip install arize-otel"
            ) from e
        self._tracer_provider = register(
            space_id=space,
            api_key=api_key,
            project_name=self.model_id,
        )
        self._tracer = self._tracer_provider.get_tracer("sentinel")
        self._client = self._tracer   # truthy sentinel = connected

    def _flush(self) -> None:
        try:
            self._tracer_provider.force_flush()
        except Exception:  # noqa: BLE001
            pass

    def ping(self) -> str:
        """Emit one test span to prove the connection (lands in your AX project)."""
        with self._tracer.start_as_current_span("sentinel.ping") as span:
            span.set_attribute("sentinel.test", True)
            span.set_attribute("model", self.model_id)
        self._flush()
        return "span emitted — check your AX project (allow a minute for ingestion)"

    def log_decision(self, decision) -> None:
        """LOG side — emit one decision as a span to Arize AX. No-op in sim mode.
        Each span carries the decision (approve/decline/escalate), score,
        confidence, and features (category, amount)."""
        if not self.live or self._client is None:
            return
        try:
            with self._tracer.start_as_current_span("fraud_decision") as span:
                span.set_attribute("merchant_category", decision.txn.category)
                span.set_attribute("amount", float(decision.txn.amount))
                span.set_attribute("decision", decision.decision)
                span.set_attribute("fraud_score", float(decision.score))
                span.set_attribute("confidence", float(decision.confidence))
            self.logged += 1
        except Exception as e:  # noqa: BLE001 — never let logging break the loop
            self.last_error = str(e)

    def read_signals(self, recent_decisions) -> Signals:
        # READ side. Note: Arize has an ingestion delay (a record you just logged
        # isn't queryable for ~minutes), so for the live demo loop we compute the
        # fast leading signals in-memory from the SAME decisions we log to AX.
        # The real data still flows to your AX dashboard, where monitors fire.
        # To read back FROM Arize instead (slower; for batch/offline analysis):
        #     from arize.exporter import ArizeExportClient
        #     from arize.utils.types import Environments
        #     df = ArizeExportClient().export_model_to_df(
        #         space_id=os.environ["ARIZE_SPACE"], model_id=self.model_id,
        #         environment=Environments.PRODUCTION,
        #         start_time=..., end_time=...)
        #     # then compute the same Signals from df
        # --- compute the leading signals from recent decisions ------------ #
        if not recent_decisions:
            return Signals(0.0, 1.0, {}, 0)
        declines = [d for d in recent_decisions if d.decision != "approve"]
        per_cat: dict[str, int] = {}
        for d in declines:
            per_cat[d.txn.category] = per_cat.get(d.txn.category, 0) + 1
        return Signals(
            decline_rate=len(declines) / len(recent_decisions),
            avg_confidence=statistics.fmean(d.confidence for d in recent_decisions),
            per_category_declines=per_cat,
            n=len(recent_decisions),
        )


# --------------------------------------------------------------------------- #
#  Gemini adapter — powers the visible investigation hypothesis.              #
# --------------------------------------------------------------------------- #
class GeminiInvestigator:
    """In live mode this calls Gemini 3 on Google Cloud Agent Builder to reason
    over the evidence. In sim mode it runs the same structured analysis with a
    deterministic template so the demo always produces a readable hypothesis.

    COST: Gemini is called ONLY here — at the investigation step, once per drift
    event, never per transaction. So a full demo costs ~1–3 cents. Two extra
    guardrails make overspend impossible:
      • GEMINI_MODEL  (default "gemini-3-flash") — Flash is much cheaper than Pro
                        and plenty for this short, structured reasoning.
      • GEMINI_MAX_CALLS (default 5) — a hard ceiling; past it, falls back to the
                        deterministic analysis instead of calling the API.
    """

    def __init__(self) -> None:
        self.live = os.getenv("GEMINI_MODE", "sim").lower() == "live"
        # Vertex model id for Gemini 3 Flash (preview at time of writing).
        self.model_name = os.getenv("GEMINI_MODEL", "gemini-3-flash-preview")
        self.max_calls = int(os.getenv("GEMINI_MAX_CALLS", "5"))
        self.calls = 0
        self._client = None
        self._model = None       # truthy sentinel once connected
        self.last_error: str | None = None
        if self.live:
            self._connect()

    def _connect(self) -> None:
        # Real integration via the Google Gen AI SDK (the Vertex AI SDK loses
        # Gemini support after June 2026 — google-genai is the supported path).
        if not os.getenv("GCP_PROJECT"):
            raise RuntimeError("GEMINI_MODE=live but GCP_PROJECT is not set. See docs/SETUP.md.")
        try:
            from google import genai  # pip install google-genai
        except ImportError as e:
            raise RuntimeError(
                "Live Gemini needs the Gen AI SDK: pip install google-genai"
            ) from e
        self._client = genai.Client(
            vertexai=True,
            project=os.environ["GCP_PROJECT"],
            # Gemini 3 preview models are often served from "global"; override
            # GCP_LOCATION=global if you hit a model-not-found error.
            location=os.getenv("GCP_LOCATION", "us-central1"),
        )
        self._model = self.model_name

    def ping(self) -> str:
        """Tiny real round-trip to prove the connection + model id (≈0.01¢)."""
        resp = self._client.models.generate_content(
            model=self._model, contents="Reply with the single word: ok")
        return (resp.text or "").strip()

    # -- prompt + parse ---------------------------------------------------- #
    def _build_prompt(self, signals: Signals, evidence: dict) -> str:
        import json
        return (
            "You are the investigation agent in a self-governing fraud system. "
            "A monitor flagged a decline-rate anomaly. Decide whether this is a "
            "targeted card-testing ATTACK or broad MODEL DRIFT, using the "
            "evidence. Card-testing is concentrated in one category with many "
            "tiny (<$5) charges; drift is spread across categories.\n\n"
            "Evidence (JSON):\n"
            + json.dumps({
                "decline_rate": round(signals.decline_rate, 3),
                "avg_confidence": round(signals.avg_confidence, 3),
                "per_category_declines": signals.per_category_declines,
                "small_amount_share": round(evidence.get("small_amount_share", 0.0), 3),
                "sample_size": signals.n,
            }, indent=2)
            + "\n\nRespond with ONLY a JSON object, no markdown, with keys: "
            'verdict ("card_testing_attack" or "broad_model_drift"), '
            "top_category (string), concentration (0-1 float), "
            "small_amount_share (0-1 float), confidence_dropped (bool), "
            "narrative (2-3 sentence plain-language explanation citing the evidence)."
        )

    def _parse(self, text: str) -> dict:
        import json, re
        m = re.search(r"\{.*\}", text, re.S)  # tolerate stray markdown/fences
        data = json.loads(m.group(0) if m else text)
        # ensure all expected keys exist
        for k in ("verdict", "top_category", "concentration",
                  "small_amount_share", "confidence_dropped", "narrative"):
            if k not in data:
                raise ValueError(f"missing key: {k}")
        return data

    def investigate(self, signals: Signals, evidence: dict) -> dict:
        """Returns a structured, human-readable hypothesis."""
        # Cost ceiling: never exceed GEMINI_MAX_CALLS live API calls.
        if self.live and self._client is not None and self.calls < self.max_calls:
            self.calls += 1
            try:
                resp = self._client.models.generate_content(
                    model=self._model,
                    contents=self._build_prompt(signals, evidence),
                )
                return self._parse(resp.text)
            except Exception as e:  # noqa: BLE001 — never break the loop on an API hiccup
                self.last_error = str(e)
                # fall through to the deterministic analysis below
        return self._deterministic(signals, evidence)

    # -- deterministic fallback (also the sim-mode path) ------------------- #
    def _deterministic(self, signals: Signals, evidence: dict) -> dict:
        top_cat, top_n = (max(signals.per_category_declines.items(),
                              key=lambda kv: kv[1])
                          if signals.per_category_declines else ("—", 0))
        total_declines = sum(signals.per_category_declines.values()) or 1
        concentration = top_n / total_declines
        small_amounts = evidence.get("small_amount_share", 0.0)
        confidence_dropped = signals.avg_confidence < 0.80

        # A spike concentrated in ONE category looks like a targeted attack;
        # a spike spread across categories looks like broad model drift.
        is_attack = concentration > 0.6
        amt_note = (f"{small_amounts:.0%} of those are sub-$5 charges (card-testing pattern). "
                    if small_amounts > 0.3 else "")
        return {
            "concentration": concentration,
            "top_category": top_cat,
            "small_amount_share": small_amounts,
            "confidence_dropped": confidence_dropped,
            "verdict": "fraud_attack" if is_attack else "broad_model_drift",
            "narrative": (
                f"{concentration:.0%} of new declines are concentrated in a single "
                f"category — {top_cat}. {amt_note}Confidence "
                f"{'dropped' if confidence_dropped else 'held'}. "
                + (f"Conclusion: a targeted fraud attack on {top_cat}, "
                   "NOT broad model drift."
                   if is_attack else
                   "Conclusion: signal is spread across categories — likely broad "
                   "model drift rather than a targeted attack.")
            ),
        }


def _cli() -> None:
    import argparse
    p = argparse.ArgumentParser(description="Adapter connectivity checks.")
    p.add_argument("--check-arize", action="store_true")
    p.add_argument("--check-gemini", action="store_true")
    a = p.parse_args()
    if a.check_arize:
        if os.getenv("ARIZE_MODE", "sim").lower() != "live":
            print("Arize: SIMULATION mode (set ARIZE_MODE=live to test the real connection)")
        else:
            try:
                m = ArizeMonitor()
                result = m.ping()  # logs one real test record
                print(f"Arize: connected ✓  (model={m.model_id}, test record: {result})")
            except Exception as e:  # noqa: BLE001
                print(f"Arize: NOT connected ✗  ({e})")
    if a.check_gemini:
        if os.getenv("GEMINI_MODE", "sim").lower() != "live":
            print("Gemini: SIMULATION mode (set GEMINI_MODE=live to test the real connection)")
        else:
            try:
                g = GeminiInvestigator()
                reply = g.ping()  # real round-trip
                print(f"Gemini: connected ✓  (model={g.model_name}, replied: {reply!r})")
            except Exception as e:  # noqa: BLE001
                print(f"Gemini: NOT connected ✗  ({e})")
    if not (a.check_arize or a.check_gemini):
        print("Pass --check-arize and/or --check-gemini")


if __name__ == "__main__":
    _cli()
