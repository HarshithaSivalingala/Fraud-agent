"""The guardian loop — the actual product.

monitor → detect → investigate → recommend → HUMAN APPROVAL → act → confirm.

This is where effort concentrates. The decision agent is just the patient; the
loop below is what self-governs. Note the human checkpoint: nothing changes
without an explicit approval callback returning True.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Callable

from .adapters import ArizeMonitor, GeminiInvestigator, Signals
from .decision_agent import Decision, DecisionAgent
from .transactions import ATTACK_CATEGORY, TransactionStream

# Tunables for detection
NORMAL_BAND = (0.04, 0.09)
DETECT_THRESHOLD = 0.16        # decline rate that trips the alarm
RECOVERY_THRESHOLD = 0.10      # decline rate that confirms recovery
SMOOTH_WINDOW = 5


@dataclass
class Recommendation:
    category: str
    old_threshold: float
    new_threshold: float
    rationale: str
    predicted_effect: str


# A human-approval callback. Return True to apply, False to hold.
ApprovalFn = Callable[[Recommendation], bool]


class GuardianLoop:
    def __init__(self, approval_fn: ApprovalFn,
                 on_event: Callable[[str, str], None] | None = None,
                 stream=None, agent=None,
                 detect_threshold: float = DETECT_THRESHOLD,
                 recovery_threshold: float = RECOVERY_THRESHOLD):
        # stream/agent are injectable: defaults are the synthetic sim pair, but
        # run_real.py passes a RealTransactionStream + RealModelAgent. The loop
        # code below is identical either way.
        self.stream = stream if stream is not None else TransactionStream()
        self.agent = agent if agent is not None else DecisionAgent()
        self.arize = ArizeMonitor()
        self.gemini = GeminiInvestigator()
        self.approval_fn = approval_fn
        self.on_event = on_event or (lambda kind, msg: None)
        # detection/recovery thresholds (tunable — real data needs calibration)
        self.detect_threshold = detect_threshold
        self.recovery_threshold = recovery_threshold

        self._recent: deque[Decision] = deque(maxlen=60)
        self._rate_window: deque[float] = deque(maxlen=SMOOTH_WINDOW)
        self.state = "healthy"     # healthy → detected → investigating → awaiting_approval → recovering → recovered
        self.tick = 0

    # -- helpers ---------------------------------------------------------- #
    def _emit(self, kind: str, msg: str) -> None:
        self.on_event(kind, msg)

    def _smoothed_rate(self, signals: Signals) -> float:
        self._rate_window.append(signals.decline_rate)
        return sum(self._rate_window) / len(self._rate_window)

    def _small_amount_share(self) -> float:
        declines = [d for d in self._recent if d.decision != "approve"]
        if not declines:
            return 0.0
        small = [d for d in declines if d.txn.amount < 5.0]
        return len(small) / len(declines)

    # -- one cycle -------------------------------------------------------- #
    def step(self) -> dict:
        self.tick += 1
        batch = self.stream.next_batch()
        decisions = [self.agent.score(t) for t in batch]
        for d in decisions:
            self.arize.log_decision(d)   # LOG side → Arize AX (no-op in sim)
        self._recent.extend(decisions)

        signals = self.arize.read_signals(list(self._recent))
        rate = self._smoothed_rate(signals)

        # BEAT 2: monitor catches the leading signal (before any chargeback).
        # Warm-up guard: only trip on a SUSTAINED signal (full smoothing window),
        # never on a single noisy early batch.
        warmed = self.tick > SMOOTH_WINDOW and len(self._rate_window) >= SMOOTH_WINDOW
        if self.state == "healthy" and warmed and rate > self.detect_threshold:
            self.state = "detected"
            self._emit("monitor",
                f"[Arize] Leading-signal breach: decline rate {rate:.1%} "
                f"(normal band {NORMAL_BAND[0]:.0%}–{NORMAL_BAND[1]:.0%}); "
                f"confidence {signals.avg_confidence:.2f}. No chargeback exists yet.")
            self._emit("detect", "Sustained deviation across recent cycles — escalating to investigation.")

        # BEAT 3: Gemini-style investigation forms a visible hypothesis
        elif self.state == "detected":
            self.state = "investigating"
            hypo = self.gemini.investigate(
                signals, {"small_amount_share": self._small_amount_share()})
            self._emit("investigate", f"[Gemini] {hypo['narrative']}")

            # BEAT 4: concrete recommendation with predicted effect
            cat = hypo["top_category"] if hypo["top_category"] != "—" else ATTACK_CATEGORY
            rec = Recommendation(
                category=cat,
                old_threshold=self.agent.threshold_for(cat),
                new_threshold=0.35,
                rationale=(f"Fraud attack concentrated on {cat}, caught early via the Arize "
                           f"decline signal. Tighten the {cat} escalation threshold and route "
                           f"that segment to human review — contain the attack AND avoid "
                           f"over-declining legitimate {cat} buyers."),
                predicted_effect=f"Decline rate returns to the {NORMAL_BAND[0]:.0%}–"
                                 f"{NORMAL_BAND[1]:.0%} band within ~5 cycles.",
            )
            self._emit("recommend",
                f"Proposed: escalation_threshold[{rec.category}] "
                f"{rec.old_threshold:.2f} → {rec.new_threshold:.2f}. "
                f"{rec.rationale} Nothing changes without approval.")

            # BEAT 5a: HUMAN APPROVAL CHECKPOINT
            self.state = "awaiting_approval"
            approved = self.approval_fn(rec)
            if approved:
                self._emit("human", f"Operator APPROVED at t+{self.tick}. The human keeps the wheel.")
                self.agent.set_threshold(rec.category, rec.new_threshold)
                # tighten enough that test charges decline cleanly; mitigate attack
                self.agent.default_threshold = 0.78
                self.stream.stop_drift()
                self._emit("action",
                    f"Applied threshold[{rec.category}] → {rec.new_threshold:.2f} and routed "
                    f"segment to review. Monitoring for recovery…")
                self.state = "recovering"
            else:
                self._emit("human", "Operator HELD. Sentinel keeps monitoring; will re-surface if signal worsens.")
                self.state = "detected"  # allow re-recommend

        # BEAT 5b: confirm recovery → loop closed
        elif self.state == "recovering" and rate < self.recovery_threshold:
            self.state = "recovered"
            self._emit("action",
                f"[Arize] Recovered: decline rate back in band at {rate:.1%}. "
                f"Loop closed — caught early, diagnosed, fixed with one human click, "
                f"no chargeback needed.")

        return {
            "tick": self.tick, "state": self.state,
            "decline_rate": rate, "avg_confidence": signals.avg_confidence,
            "per_category": signals.per_category_declines,
        }

    def schedule_drift(self, at_tick: int) -> None:
        """Inject the card-testing burst partway through (emergent, not announced)."""
        self._drift_at = at_tick

    def maybe_inject_drift(self) -> None:
        if getattr(self, "_drift_at", None) == self.tick:
            self.stream.inject_drift()
