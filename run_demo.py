#!/usr/bin/env python3
"""Run the Sentinel guardian loop in the terminal (simulation mode, no creds).

    python run_demo.py            # auto-approve the recommendation
    python run_demo.py --manual   # pause and ask YOU to approve (human-in-loop)

Switch to real integrations by exporting ARIZE_MODE=live and GEMINI_MODE=live
(see docs/SETUP.md). The loop code does not change.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

from sentinel.guardian import GuardianLoop, Recommendation  # noqa: E402

C = {"monitor": "\033[36m", "detect": "\033[33m", "investigate": "\033[35m",
     "recommend": "\033[34m", "human": "\033[1;33m", "action": "\033[32m",
     "end": "\033[0m", "dim": "\033[2m"}


def banner(state: str, rate: float, conf: float, tick: int) -> str:
    bar_len = int(min(rate, 0.45) / 0.45 * 30)
    color = "\033[32m" if rate < 0.10 else "\033[33m" if rate < 0.18 else "\033[31m"
    bar = color + "█" * bar_len + "\033[0m" + "·" * (30 - bar_len)
    return (f"  t+{tick:<3} decline {color}{rate:5.1%}\033[0m  conf {conf:.2f}  "
            f"[{bar}]  {C['dim']}{state}{C['end']}")


def make_approval(manual: bool):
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
        ans = input("  Approve this change? [y/N] ").strip().lower()
        return ans in ("y", "yes")
    return approve


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manual", action="store_true", help="ask you to approve")
    ap.add_argument("--cycles", type=int, default=45)
    ap.add_argument("--speed", type=float, default=0.25, help="seconds per cycle")
    args = ap.parse_args()

    arize_live = os.getenv("ARIZE_MODE", "sim").lower() == "live"
    gemini_live = os.getenv("GEMINI_MODE", "sim").lower() == "live"
    status = (f"Arize: {'LIVE' if arize_live else 'sim'}  ·  "
              f"Gemini: {'LIVE' if gemini_live else 'sim'}")
    print("\n  \033[1mSENTINEL\033[0m — self-governing fraud-decision agent  "
          f"{C['dim']}({status}){C['end']}")
    print(f"  {C['dim']}monitor → detect → investigate → recommend → approve → act → recover{C['end']}\n")

    def on_event(kind: str, msg: str) -> None:
        c = C.get(kind, "")
        print(f"\n  {c}● {kind.upper():<11}{C['end']} {msg}\n")

    loop = GuardianLoop(approval_fn=make_approval(args.manual), on_event=on_event)
    loop.schedule_drift(at_tick=12)  # emergent burst partway through

    for _ in range(args.cycles):
        loop.maybe_inject_drift()
        snap = loop.step()
        print(banner(snap["state"], snap["decline_rate"], snap["avg_confidence"], snap["tick"]))
        if snap["state"] == "recovered":
            print(f"\n  {C['action']}✓ Loop closed. The agent caught the attack early, diagnosed it, "
                  f"recommended the fix, and a human approved it.{C['end']}\n")
            break
        time.sleep(args.speed)


if __name__ == "__main__":
    main()
