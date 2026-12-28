"""Exact independent-question probabilities with equal question weights."""
from math import comb

import numpy as np

LEVELS = ("خیلی سخت", "سخت", "متوسط", "آسان")


def predict_user(rates, counts, threshold):
    if len(rates) != len(counts) or not counts:
        raise ValueError("Rates and counts must have matching, nonempty lengths.")
    if any(not isinstance(n, int) or n < 0 for n in counts) or sum(counts) == 0:
        raise ValueError("Counts must be nonnegative integers with a positive sum.")
    if any(not 0 <= p <= 1 for p in rates) or not 0 <= threshold <= 100:
        raise ValueError("Probabilities or threshold outside bounds.")
    distribution = np.array([1.0])
    for p, n in zip(rates, counts):
        level = np.array([comb(n, k) * p ** k * (1-p) ** (n-k)
                          for k in range(n+1)])
        distribution = np.convolve(distribution, level)
    distribution /= distribution.sum()
    total = sum(counts)
    minimum = next(k for k in range(total+1) if 100*k/total >= threshold)
    return {
        "expected_score": 100 * sum(p*n for p, n in zip(rates, counts)) / total,
        "pass_probability": float(distribution[minimum:].sum()),
        "minimum_correct": minimum,
        "distribution": distribution,
    }
