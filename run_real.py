#!/usr/bin/env python3
"""Run the guardian loop on REAL data with a REAL trained model.

Prereqs (one time):
  1. Download https://www.kaggle.com/datasets/kartik2112/fraud-detection
     and put fraudTrain.csv + fraudTest.csv in ./data/
  2. pip install scikit-learn joblib pandas
  3. python train_model.py            # produces model.joblib

Then:
  python run_real.py --manual         # real transactions, real model, you approve

With ARIZE_MODE=live / GEMINI_MODE=live in .env, every real decision streams to
Arize AX and the investigation is done by real Gemini.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

from sentinel.dataset import RealTransactionStream          # noqa: E402
from sentinel.guardian import GuardianLoop, Recommendation  # noqa: E402
from sentinel.model import RealModelAgent                   # noqa: E402

C = {"monitor": "\033[36m", "detect": "\033[33m", "investigate": "\033[35m",
     "recommend": "\033[34m", "human": "\033[1;33m", "action": "\033[32m",
     "end": "\033[0m", "dim": "\033[2m"}


def banner(state, rate, conf, tick):
    n = int(min(rate, 0.45) / 0.45 * 30)
    color = "\033[32m" if rate < 0.10 else "\033[33m" if rate < 0.18 else "\033[31m"
    bar = color + "█" * n + "\033[0m" + "·" * (30 - n)
    return (f"  t+{tick:<3} decline {color}{rate:5.1%}\033[0m  conf {conf:.2f}  "
            f"[{bar}]  {C['dim']}{state}{C['end']}")


def make_approval(manual):
    def approve(rec: Recommendation) -> bool:
        print(f"\n  {C['human']}╔══ HUMAN APPROVAL REQUIRED ════════════════════════════╗{C['end']}")
        print(f"  {C['human']}║{C['end']}  Change : escalation_threshold[{rec.category}] "
              f"{rec.old_threshold:.2f} → {rec.new_threshold:.2f}")
        print(f"  {C['human']}║{C['end']}  Why    : {rec.rationale}")
        print(f"  {C['human']}║{C['end']}  Effect : {rec.predicted_effect}")
        print(f"  {C['human']}╚═══════════════════════════════════════════════════════╝{C['end']}")
        if not manual:
            print(f"  {C['dim']}(auto-approving — run with --manual to decide yourself){C['end']}")
            return True
        return input("  Approve this change? [y/N] ").strip().lower() in ("y", "yes")
    return approve


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manual", action="store_true")
    ap.add_argument("--data", default="data/fraudTest.csv")
    ap.add_argument("--model", default="model.joblib")
    ap.add_argument("--attack-category", default="shopping_net")
    ap.add_argument("--cycles", type=int, default=60)
    ap.add_argument("--speed", type=float, default=0.4)
    ap.add_argument("--drift-at", type=int, default=12)
    # calibration knobs (tune to the trained model — see SETUP.md)
    ap.add_argument("--escalate", type=float, default=0.50, help="p(fraud) to escalate")
    ap.add_argument("--decline", type=float, default=0.80, help="p(fraud) to decline")
    ap.add_argument("--detect", type=float, default=0.16, help="decline rate that trips the alarm")
    ap.add_argument("--recovery", type=float, default=0.10, help="decline rate that confirms recovery")
    args = ap.parse_args()

    if not Path(args.data).is_file():
        sys.exit(f"Missing {args.data}. Download the dataset into ./data/ (see file header).")

    arize_live = os.getenv("ARIZE_MODE", "sim").lower() == "live"
    gemini_live = os.getenv("GEMINI_MODE", "sim").lower() == "live"
    print(f"\n  \033[1mSENTINEL\033[0m — REAL data + REAL model  "
          f"{C['dim']}(Arize: {'LIVE' if arize_live else 'sim'} · "
          f"Gemini: {'LIVE' if gemini_live else 'sim'}){C['end']}")

    stream = RealTransactionStream(args.data, attack_category=args.attack_category)
    agent = RealModelAgent(model_path=args.model,
                           decline_threshold=args.decline, default_threshold=args.escalate)
    print(f"  {C['dim']}dataset: {args.data} · model: {args.model} · "
          f"attack category: {args.attack_category}{C['end']}\n")

    def on_event(kind, msg):
        print(f"\n  {C.get(kind, '')}● {kind.upper():<11}{C['end']} {msg}\n")

    loop = GuardianLoop(approval_fn=make_approval(args.manual), on_event=on_event,
                        stream=stream, agent=agent,
                        detect_threshold=args.detect, recovery_threshold=args.recovery)
    loop.schedule_drift(at_tick=args.drift_at)

    for _ in range(args.cycles):
        loop.maybe_inject_drift()
        snap = loop.step()
        print(banner(snap["state"], snap["decline_rate"], snap["avg_confidence"], snap["tick"]))
        if snap["state"] == "recovered":
            print(f"\n  {C['action']}✓ Loop closed on REAL data. Caught the attack early, "
                  f"diagnosed it, recommended the fix, human approved.{C['end']}\n")
            break
        time.sleep(args.speed)

    if arize_live:
        loop.arize._flush()
        print(f"  {C['dim']}Flushed {loop.arize.logged} decisions to Arize AX.{C['end']}")


if __name__ == "__main__":
    main()
