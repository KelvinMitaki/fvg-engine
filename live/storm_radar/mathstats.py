"""Small stdlib-only math/statistics helpers (OLS, ridge, AUC, quantiles)."""
from __future__ import annotations

import math
from typing import Iterable, Sequence


def mean(xs: Sequence[float]) -> float:
    return sum(xs) / len(xs) if xs else 0.0


def variance(xs: Sequence[float], ddof: int = 0) -> float:
    n = len(xs)
    if n <= ddof:
        return 0.0
    m = mean(xs)
    return sum((x - m) ** 2 for x in xs) / (n - ddof)


def stdev(xs: Sequence[float], ddof: int = 0) -> float:
    return math.sqrt(variance(xs, ddof))


def solve_linear(A: list[list[float]], b: list[float]) -> list[float]:
    """Gaussian elimination with partial pivoting for small dense systems."""
    n = len(b)
    M = [list(A[i]) + [b[i]] for i in range(n)]
    for col in range(n):
        pivot = col
        best = abs(M[col][col])
        for r in range(col + 1, n):
            v = abs(M[r][col])
            if v > best:
                best = v
                pivot = r
        if best < 1e-15:
            # add tiny ridge-like jitter to diagonal and continue
            M[col][col] += 1e-12
        elif pivot != col:
            M[col], M[pivot] = M[pivot], M[col]
        pv = M[col][col]
        if abs(pv) < 1e-18:
            continue
        for r in range(col + 1, n):
            f = M[r][col] / pv
            if f == 0.0:
                continue
            Mr = M[r]
            Mc = M[col]
            for c in range(col, n + 1):
                Mr[c] -= f * Mc[c]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        s = M[r][n]
        Mr = M[r]
        for c in range(r + 1, n):
            s -= Mr[c] * x[c]
        d = Mr[r]
        x[r] = s / d if abs(d) > 1e-18 else 0.0
    return x


def fit_ols(X: Sequence[Sequence[float]], y: Sequence[float], ridge: float = 0.0):
    """Standardized OLS / ridge fit. Returns (means, sds, coef) with intercept last."""
    n = len(X)
    if n == 0 or not X[0]:
        return [], [], [0.0]
    p = len(X[0])
    means = [sum(row[j] for row in X) / n for j in range(p)]
    sds = []
    for j in range(p):
        v = sum((row[j] - means[j]) ** 2 for row in X) / n
        sds.append(math.sqrt(v) if v > 1e-18 else 1.0)
    dim = p + 1
    A = [[0.0] * dim for _ in range(dim)]
    b = [0.0] * dim
    for i in range(n):
        row = X[i]
        zi = [(row[j] - means[j]) / sds[j] for j in range(p)]
        yi = y[i]
        for r in range(dim):
            zr = zi[r] if r < p else 1.0
            b[r] += zr * yi
            Ar = A[r]
            for c in range(r, dim):
                zc = zi[c] if c < p else 1.0
                Ar[c] += zr * zc
    for r in range(dim):
        for c in range(r):
            A[r][c] = A[c][r]
    if ridge > 0.0:
        # ridge is a per-sample L2 penalty on standardized features
        lam = ridge * n
        for j in range(p):
            A[j][j] += lam
    coef = solve_linear(A, b)
    return means, sds, coef


def predict_ols(row: Sequence[float], means: Sequence[float],
                sds: Sequence[float], coef: Sequence[float]) -> float:
    s = coef[-1]
    for j in range(len(row)):
        sd = sds[j] if j < len(sds) and sds[j] else 1.0
        s += coef[j] * (row[j] - means[j]) / sd
    return s


def percentile(sorted_xs: Sequence[float], p: float) -> float:
    if not sorted_xs:
        return 0.0
    if p <= 0:
        return sorted_xs[0]
    if p >= 1:
        return sorted_xs[-1]
    k = (len(sorted_xs) - 1) * p
    lo = int(math.floor(k))
    hi = int(math.ceil(k))
    if lo == hi:
        return sorted_xs[lo]
    return sorted_xs[lo] * (hi - k) + sorted_xs[hi] * (k - lo)


def auc_score(labels: Sequence[int], scores: Sequence[float]) -> float:
    """Rank-based AUC with tie handling."""
    pairs = sorted(zip(scores, labels), key=lambda x: x[0])
    n_pos = sum(labels)
    n_neg = len(labels) - n_pos
    if n_pos == 0 or n_neg == 0:
        return 0.5
    rank_sum = 0.0
    i = 0
    n = len(pairs)
    rank = 1
    while i < n:
        j = i + 1
        while j < n and pairs[j][0] == pairs[i][0]:
            j += 1
        avg_rank = (rank + (rank + (j - i) - 1)) / 2.0
        for k in range(i, j):
            if pairs[k][1]:
                rank_sum += avg_rank
        rank += (j - i)
        i = j
    return (rank_sum - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)


def safe_div(a: float, b: float, default: float = 0.0) -> float:
    if b is None or b == 0:
        return default
    try:
        v = a / b
        return v if math.isfinite(v) else default
    except Exception:
        return default


def clip(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else hi if v > hi else v


def sigmoid(z: float) -> float:
    if z >= 0:
        ez = math.exp(-min(z, 700.0))
        return 1.0 / (1.0 + ez)
    ez = math.exp(max(z, -700.0))
    return ez / (1.0 + ez)


def fit_platt(scores: Sequence[float], labels: Sequence[int],
              max_iter: int = 60, tol: float = 1e-10):
    """Fit Platt scaling P(y=1)=sigmoid(a + b*score) by Newton-Raphson.

    Returns (a, b). Calibration is fit on out-of-fold / held-out model scores.
    """
    n = len(scores)
    if n < 20:
        return 0.0, 0.0
    a = 0.0
    b = 1.0
    for _ in range(max_iter):
        g0 = g1 = h00 = h01 = h11 = 0.0
        for s, y in zip(scores, labels):
            p = sigmoid(a + b * s)
            w = p * (1.0 - p)
            e = y - p
            g0 += e
            g1 += e * s
            h00 += w
            h01 += w * s
            h11 += w * s * s
        h00 += 1e-9
        h11 += 1e-9
        det = h00 * h11 - h01 * h01
        if abs(det) < 1e-18:
            break
        da = (h11 * g0 - h01 * g1) / det
        db = (-h01 * g0 + h00 * g1) / det
        # limit step for numerical stability
        step = max(abs(da), abs(db))
        if step > 5.0:
            da *= 5.0 / step
            db *= 5.0 / step
        a += da
        b += db
        if abs(da) + abs(db) < tol:
            break
    if not (math.isfinite(a) and math.isfinite(b)):
        return 0.0, 0.0
    return a, b


def apply_platt(score: float, a: float, b: float) -> float:
    return sigmoid(a + b * score)


def brier(labels: Sequence[int], probs: Sequence[float]) -> float:
    if not labels:
        return 0.0
    return sum((p - y) ** 2 for p, y in zip(probs, labels)) / len(labels)


def logloss(labels: Sequence[int], probs: Sequence[float], eps: float = 1e-6) -> float:
    if not labels:
        return 0.0
    s = 0.0
    for p, y in zip(probs, labels):
        q = min(1.0 - eps, max(eps, p))
        s -= y * math.log(q) + (1 - y) * math.log(1.0 - q)
    return s / len(labels)
