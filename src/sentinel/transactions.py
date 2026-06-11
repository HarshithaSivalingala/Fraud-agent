"""The 'patient': a synthetic transaction stream with an injectable drift event.

Synthetic is deliberate — full control, no privacy issues. The drift is a REAL
emergent consequence of a shifted input distribution (a card-testing burst
concentrated on one merchant category), NOT a hard-coded `cause_drift = True`
flag. The decision agent then visibly misbehaves when the world shifts.
"""
from __future__ import annotations

import random
from dataclasses import dataclass

CATEGORIES = [
    "Grocery", "Fuel", "Restaurant", "Electronics",
    "Travel", "Pharmacy", "Streaming", "Apparel",
]
ATTACK_CATEGORY = "Electronics"  # where the card-testing burst concentrates
BASE_FRAUD_RATE = 0.05


@dataclass
class Transaction:
    card_id: str
    category: str
    amount: float
    is_attack: bool = False        # synthetic-mode attack flag (sim only)
    hour: int = 0                  # hour of day 0-23 (used by the real model)
    is_fraud: bool = False         # ground-truth label from the real dataset
    features: dict | None = None   # raw model-input fields for the trained model


class TransactionStream:
    """Generates batches of transactions. Call `inject_drift()` partway through
    to start a card-testing burst on ATTACK_CATEGORY."""

    def __init__(self, seed: int | None = 7):
        self._rng = random.Random(seed)
        self._drifting = False

    def inject_drift(self) -> None:
        self._drifting = True

    def stop_drift(self) -> None:
        """Mitigation: the attack segment has been routed away / blocked."""
        self._drifting = False

    def next_batch(self, size: int = 12) -> list[Transaction]:
        batch: list[Transaction] = []
        for _ in range(size):
            category = self._rng.choice(CATEGORIES)
            is_attack = False
            # During drift, ~55% of traffic becomes tiny card-testing charges on
            # one category — a concentrated, recognizable fraud pattern.
            if self._drifting and self._rng.random() < 0.55:
                category = ATTACK_CATEGORY
                is_attack = True
            if is_attack:
                amount = round(self._rng.uniform(0.5, 4.5), 2)  # "test" charges
            else:
                amount = round(self._rng.uniform(8, 188), 2)
            batch.append(Transaction(
                card_id="•" + str(1000 + self._rng.randint(0, 8999)),
                category=category,
                amount=amount,
                is_attack=is_attack,
            ))
        return batch
