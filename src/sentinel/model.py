"""The real decision agent — a trained fraud classifier.

Loads a scikit-learn model (model.joblib, produced by train_model.py) and scores
real transactions: predict fraud probability → approve / escalate / decline.
The escalation threshold per category is the lever the guardian loop adjusts
(with human approval), exactly like the simple agent — so the loop code is
unchanged whether it drives the stub or this real model.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from .dataset import FEATURE_COLUMNS
from .decision_agent import Decision
from .transactions import Transaction


@dataclass
class RealModelAgent:
    model_path: str = "model.joblib"
    decline_threshold: float = 0.80     # p(fraud) ≥ this → decline
    default_threshold: float = 0.50     # p(fraud) ≥ this → escalate (the lever)
    thresholds: dict[str, float] = field(default_factory=dict)  # per-category overrides

    def __post_init__(self) -> None:
        import joblib
        if not Path(self.model_path).is_file():
            raise FileNotFoundError(
                f"Trained model not found at {self.model_path}. "
                f"Run: python train_model.py  (see docs/SETUP.md §Real data)."
            )
        self._model = joblib.load(self.model_path)

    # -- the lever the guardian pulls ------------------------------------ #
    def threshold_for(self, category: str) -> float:
        return self.thresholds.get(category, self.default_threshold)

    def set_threshold(self, category: str, value: float) -> None:
        self.thresholds[category] = value

    # -- scoring --------------------------------------------------------- #
    def score(self, txn: Transaction) -> Decision:
        feats = txn.features or {"category": txn.category, "amt": txn.amount,
                                 "hour": txn.hour}
        row = pd.DataFrame([[feats[c] for c in FEATURE_COLUMNS]], columns=FEATURE_COLUMNS)
        p_fraud = float(self._model.predict_proba(row)[0][1])

        thr = self.threshold_for(txn.category)
        if p_fraud >= self.decline_threshold:
            decision = "decline"
        elif p_fraud >= thr:
            decision = "escalate"
        else:
            decision = "approve"
        # confidence = probability of the predicted class
        confidence = max(p_fraud, 1.0 - p_fraud)
        return Decision(txn=txn, score=round(p_fraud, 3),
                        confidence=round(confidence, 3), decision=decision)
