#!/usr/bin/env python3
"""Web UI for the Sentinel guardian loop.

Runs the REAL guardian loop in a background thread and streams it to the browser
(live chart, agent reasoning, and a working Approve button) via Server-Sent
Events. No terminal needed.

    pip install flask
    python server.py            # → http://localhost:8000

Modes are automatic:
  • If model.joblib + data/fraudTest.csv exist → REAL data + REAL trained model.
  • Otherwise → the built-in synthetic stream (still a full, working demo).
Arize / Gemini are live or sim based on your .env (ARIZE_MODE / GEMINI_MODE).
"""
from __future__ import annotations

import json
import os
import queue
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

from flask import Flask, Response, jsonify, send_from_directory  # noqa: E402

from sentinel.guardian import GuardianLoop, Recommendation  # noqa: E402

WEB_DIR = Path(__file__).parent / "web"
app = Flask(__name__)


class LoopRunner:
    """Owns one run of the guardian loop and a queue of events for the browser."""

    def __init__(self) -> None:
        self.events: queue.Queue = queue.Queue()
        self.approval_ready = threading.Event()
        self.approval_value = False
        self.thread: threading.Thread | None = None
        self.mode = "sim"

    # -- helpers --------------------------------------------------------- #
    def _push(self, obj: dict) -> None:
        self.events.put(obj)

    def _build_loop(self) -> GuardianLoop:
        use_real = (Path("model.joblib").is_file()
                    and Path("data/fraudTest.csv").is_file())
        stream = agent = None
        if use_real:
            from sentinel.dataset import RealTransactionStream
            from sentinel.model import RealModelAgent
            stream = RealTransactionStream("data/fraudTest.csv",
                                           attack_category="shopping_net")
            agent = RealModelAgent("model.joblib")
            self.mode = "real"
        else:
            self.mode = "sim"

        def on_event(kind: str, msg: str) -> None:
            self._push({"type": "event", "kind": kind, "msg": msg})

        return GuardianLoop(approval_fn=self._approval, on_event=on_event,
                            stream=stream, agent=agent)

    def _approval(self, rec: Recommendation) -> bool:
        # Send the structured recommendation to the browser and wait for a click.
        self._push({"type": "recommendation",
                    "category": rec.category,
                    "old": rec.old_threshold, "new": rec.new_threshold,
                    "rationale": rec.rationale, "predicted": rec.predicted_effect})
        self.approval_ready.clear()
        self.approval_ready.wait()          # blocks until /approve or /hold
        return self.approval_value

    # -- run ------------------------------------------------------------- #
    def start(self) -> None:
        if self.thread and self.thread.is_alive():
            return
        self.events = queue.Queue()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self) -> None:
        try:
            loop = self._build_loop()
        except Exception as e:  # noqa: BLE001
            self._push({"type": "error", "msg": str(e)})
            return
        arize_live = loop.arize.live
        gemini_live = loop.gemini.live
        self._push({"type": "boot", "mode": self.mode,
                    "arize": "live" if arize_live else "sim",
                    "gemini": "live" if gemini_live else "sim"})
        loop.schedule_drift(at_tick=12)
        settle = 0
        for _ in range(90):
            loop.maybe_inject_drift()
            snap = loop.step()
            self._push({"type": "tick", "tick": snap["tick"],
                        "decline": round(snap["decline_rate"], 4),
                        "confidence": round(snap["avg_confidence"], 3),
                        "state": snap["state"],
                        "throughput": snap["tick"] * 12})
            if snap["state"] == "recovered":
                if settle == 0:
                    self._push({"type": "recovered",
                                "decline": round(snap["decline_rate"], 4)})
                settle += 1
                # keep streaming a flat, healthy tail so recovery is clearly visible
                if settle >= 8:
                    break
            time.sleep(0.9)
        if arize_live:
            loop.arize._flush()
        self._push({"type": "done", "logged": getattr(loop.arize, "logged", 0)})


runner = LoopRunner()


@app.route("/")
def index():
    return send_from_directory(WEB_DIR, "live.html")


@app.route("/start", methods=["POST"])
def start():
    runner.start()
    return jsonify(ok=True)


@app.route("/approve", methods=["POST"])
def approve():
    runner.approval_value = True
    runner.approval_ready.set()
    return jsonify(ok=True)


@app.route("/hold", methods=["POST"])
def hold():
    runner.approval_value = False
    runner.approval_ready.set()
    return jsonify(ok=True)


@app.route("/stream")
def stream():
    def gen():
        while True:
            try:
                obj = runner.events.get(timeout=30)
            except queue.Empty:
                yield ": keepalive\n\n"
                continue
            yield f"data: {json.dumps(obj)}\n\n"
            if obj.get("type") in ("done", "error"):
                break
    return Response(gen(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


if __name__ == "__main__":
    # PORT/HOST come from the environment when deployed (Render, Cloud Run, etc.);
    # default to localhost for local dev.
    port = int(os.environ.get("PORT", "8000"))
    host = os.environ.get("HOST", "127.0.0.1")
    print(f"\n  Sentinel UI → http://{host}:{port}\n")
    app.run(host=host, port=port, threaded=True)
