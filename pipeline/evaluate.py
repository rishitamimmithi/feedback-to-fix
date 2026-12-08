"""Phase 4: LLM labels vs human gold labels (Rishita's evaluation decisions, 2026-12-09).

- Headline accuracy and Cohen's kappa use PROBLEM units only (gold label is not "praise").
  The classifier sees the decomposer's polarity tag, so praise agreement is partly free and
  would inflate the headline (independent review, finding 11).
- Praise agreement is reported separately.
- The majority-class baseline (always predict the most common gold problem label) is reported next
  to the headline, so the classifier is compared with a trivial guesser (Rishita, 2026-12-08).
"""

from collections import Counter

from sklearn.metrics import cohen_kappa_score

PRAISE = "praise"


def problem_metrics(pairs: list[tuple[str, str]]) -> dict:
    """pairs = (gold, predicted) for units whose GOLD label is a problem label."""
    if not pairs:
        return {"n": 0, "accuracy": None, "cohen_kappa": None, "majority_baseline": None}
    gold = [g for g, _ in pairs]
    pred = [p for _, p in pairs]
    majority_label, majority_count = Counter(gold).most_common(1)[0]
    kappa = cohen_kappa_score(gold, pred) if len(set(gold) | set(pred)) > 1 else None
    return {"n": len(pairs), "accuracy": round(sum(g == p for g, p in pairs) / len(pairs), 3),
            "cohen_kappa": round(float(kappa), 3) if kappa is not None else None,
            "majority_baseline": {"label": majority_label, "accuracy": round(majority_count / len(pairs), 3)}}


def praise_metrics(pairs: list[tuple[str, str]]) -> dict:
    """Agreement on praise, over all units: recall (gold praise found) and precision (predicted praise right)."""
    gold_praise = [p for g, p in pairs if g == PRAISE]
    pred_praise = [g for g, p in pairs if p == PRAISE]
    return {"gold_praise": len(gold_praise), "predicted_praise": len(pred_praise),
            "recall": round(sum(p == PRAISE for p in gold_praise) / len(gold_praise), 3) if gold_praise else None,
            "precision": round(sum(g == PRAISE for g in pred_praise) / len(pred_praise), 3) if pred_praise else None}


def evaluate(units: list[dict]) -> dict:
    """units: dicts with "gold" and "pred" labels. Returns the headline (problem-only) and praise blocks."""
    pairs = [(u["gold"], u["pred"]) for u in units]
    return {"headline_problem_labels": problem_metrics([(g, p) for g, p in pairs if g != PRAISE]),
            "praise": praise_metrics(pairs)}
