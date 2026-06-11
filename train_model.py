#!/usr/bin/env python3
"""Train the fraud classifier on the real Kaggle dataset.

    python train_model.py            # uses data/fraudTrain.csv + data/fraudTest.csv
    python train_model.py --train path --test path --out model.joblib

Downloads: https://www.kaggle.com/datasets/kartik2112/fraud-detection
Put fraudTrain.csv and fraudTest.csv in ./data/ first.

Trains a logistic-regression pipeline (one-hot category + scaled amount/hour)
with balanced class weights (fraud is ~0.5% of rows), reports metrics on the
held-out test file, and saves the trained model to model.joblib.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

from sentinel.dataset import FEATURE_COLUMNS, _load_frame  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--train", default="data/fraudTrain.csv")
    ap.add_argument("--test", default="data/fraudTest.csv")
    ap.add_argument("--out", default="model.joblib")
    args = ap.parse_args()

    import joblib
    from sklearn.compose import ColumnTransformer
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import classification_report, roc_auc_score
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OneHotEncoder, StandardScaler

    for p in (args.train, args.test):
        if not Path(p).is_file():
            sys.exit(f"Missing {p} — download the dataset into ./data/ (see file header).")

    print(f"Loading {args.train} …")
    train = _load_frame(args.train)
    print(f"Loading {args.test} …")
    test = _load_frame(args.test)
    print(f"  train rows: {len(train):,}   fraud: {int(train['is_fraud'].sum()):,} "
          f"({train['is_fraud'].mean():.2%})")

    X_train, y_train = train[FEATURE_COLUMNS], train["is_fraud"]
    X_test, y_test = test[FEATURE_COLUMNS], test["is_fraud"]

    pre = ColumnTransformer([
        ("cat", OneHotEncoder(handle_unknown="ignore"), ["category"]),
        ("num", StandardScaler(), ["amt", "hour"]),
    ])
    model = Pipeline([
        ("pre", pre),
        ("clf", LogisticRegression(max_iter=1000, class_weight="balanced")),
    ])

    print("Training …")
    model.fit(X_train, y_train)

    proba = model.predict_proba(X_test)[:, 1]
    preds = (proba >= 0.5).astype(int)
    print("\n=== Test-set performance ===")
    print(classification_report(y_test, preds, digits=3))
    print(f"ROC-AUC: {roc_auc_score(y_test, proba):.3f}")

    joblib.dump(model, args.out)
    print(f"\nSaved trained model → {args.out}")
    print("Next: python run_real.py --manual")


if __name__ == "__main__":
    main()
