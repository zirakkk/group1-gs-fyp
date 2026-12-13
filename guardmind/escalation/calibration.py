"""Calibration: turn raw confidence scores into honest probabilities (decision 0004).

A calibrated 0.9 means the answer is right about 9 times in 10.
- PlattScaler learns the mapping from past cases where the true answer is known.
- ece() and brier() measure how honest a set of probabilities is (0 = perfect).
- choose_threshold() picks the lowest threshold that keeps accepted answers
  within the allowed error rate (default 5%).
"""
import math


def _sigmoid(z: float) -> float:
    if z >= 0:
        return 1 / (1 + math.exp(-z))
    e = math.exp(z)
    return e / (1 + e)


class PlattScaler:
    """Fits p = sigmoid(a * score + b) to past outcomes."""

    def __init__(self):
        self.a = 1.0
        self.b = 0.0

    def fit(self, scores: list[float], correct: list[bool], iterations: int = 100):
        # Platt's smoothed targets: never exactly 0 or 1, so the fit cannot blow up
        n_pos = sum(correct)
        n_neg = len(correct) - n_pos
        hi = (n_pos + 1) / (n_pos + 2)
        lo = 1 / (n_neg + 2)
        targets = [hi if c else lo for c in correct]

        a, b = 0.0, 0.0
        for _ in range(iterations):          # Newton's method on the log loss
            ga = gb = haa = hab = hbb = 0.0
            for s, t in zip(scores, targets):
                p = _sigmoid(a * s + b)
                ga += (p - t) * s
                gb += p - t
                w = p * (1 - p)
                haa += w * s * s
                hab += w * s
                hbb += w
            haa += 1e-6
            hbb += 1e-6
            det = haa * hbb - hab * hab
            if det <= 0:
                break
            da = (hbb * ga - hab * gb) / det
            db = (haa * gb - hab * ga) / det
            a -= da
            b -= db
            if abs(da) < 1e-9 and abs(db) < 1e-9:
                break
        self.a, self.b = a, b
        return self

    def predict(self, score: float) -> float:
        return _sigmoid(self.a * score + self.b)


def brier(probs: list[float], correct: list[bool]) -> float:
    """Mean squared gap between probability and outcome (0 = perfect)."""
    return sum((p - c) ** 2 for p, c in zip(probs, correct)) / len(probs)


def ece(probs: list[float], correct: list[bool], bins: int = 10) -> float:
    """Expected calibration error: average gap between confidence and accuracy."""
    groups = [[] for _ in range(bins)]
    for p, c in zip(probs, correct):
        groups[min(int(p * bins), bins - 1)].append((p, c))
    total = 0.0
    for g in groups:
        if g:
            conf = sum(p for p, _ in g) / len(g)
            acc = sum(c for _, c in g) / len(g)
            total += abs(conf - acc) * len(g) / len(probs)
    return total


def choose_threshold(probs: list[float], correct: list[bool],
                     max_error: float = 0.05, min_accepted: int = 20) -> float | None:
    """Lowest threshold whose accepted answers are at most `max_error` wrong.

    Returns None if no threshold is safe: then every case goes to the officer.
    """
    for t in sorted(set(probs)):
        accepted = [c for p, c in zip(probs, correct) if p >= t]
        if len(accepted) < min_accepted:
            return None
        error = 1 - sum(accepted) / len(accepted)
        if error <= max_error:
            return t
    return None
