"""The decision agent — deliberately simple.

It scores each transaction approve / decline / escalate. It does NOT need to be
a good fraud model, only a believable one that visibly misbehaves when the
input distribution shifts. Discipline: this is the patient, not the product.
The lever the guardian loop pulls is `thresholds[category]`.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

from .transactions import Transaction


@dataclass
class Decision:
    txn: Transaction
    score: float
    confidence: float
    decision: str  # "approve" | "escalate" | "decline"


@dataclass
class DecisionAgent:
    default_threshold: float = 0.55
    thresholds: dict[str, float] = field(default_factory=dict)
    _rng: random.Random = field(default_factory=lambda: random.Random(11))

    def threshold_for(self, category: str) -> float:
        return self.thresholds.get(category, self.default_threshold)

    def set_threshold(self, category: str, value: float) -> None:
        """The single lever the guardian loop adjusts (with human approval)."""
        self.thresholds[category] = value

    def score(self, txn: Transaction) -> Decision:
        if txn.is_attack:
            # Card-testing charges look risky to this simple model, but it
            # can't tell them apart cleanly at the default threshold.
            raw = 0.45 + self._rng.random() * 0.5
            confidence = 0.55 + self._rng.random() * 0.2
        else:
            fraud = self._rng.random() < 0.05
            raw = (0.6 + self._rng.random() * 0.4) if fraud else self._rng.random() * 0.5
            confidence = 0.85 + self._rng.random() * 0.12

        thr = self.threshold_for(txn.category)
        if raw >= thr:
            decision = "decline" if raw > 0.8 else "escalate"
        else:
            decision = "approve"
        return Decision(txn=txn, score=round(raw, 3),
                        confidence=round(confidence, 3), decision=decision)
