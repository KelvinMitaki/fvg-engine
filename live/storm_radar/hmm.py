"""Minimal Gaussian HMM (diagonal covariance) copy for live CE-2 features.

This mirrors scripts/research/multi_resolution_hmm.py (Baum-Welch EM and causal
forward filter) so the pre-fitted live artifact reproduces the frozen feature
definition.
"""
from __future__ import annotations

import math

LOG2PI = math.log(2.0 * math.pi)


def _gauss_logb(x, mu, var, d):
    K = len(mu)
    out = [0.0] * K
    for k in range(K):
        mk = mu[k]
        vk = var[k]
        s = 0.0
        for j in range(d):
            diff = x[j] - mk[j]
            s += diff * diff / vk[j]
        lv = 0.0
        for j in range(d):
            lv += math.log(vk[j])
        out[k] = -0.5 * (d * LOG2PI + lv + s)
    return out


def hmm_filter(seq, params):
    pi = params["pi"]
    A = params["A"]
    mu = params["mu"]
    var = params["var"]
    K = len(pi)
    d = len(mu[0])
    alpha = None
    out = []
    for t, x in enumerate(seq):
        logb = _gauss_logb(x, mu, var, d)
        m = max(logb)
        b = [math.exp(v - m) for v in logb]
        if t == 0:
            u = [pi[k] * b[k] for k in range(K)]
        else:
            u = [0.0] * K
            for k in range(K):
                s = 0.0
                for i in range(K):
                    s += alpha[i] * A[i][k]
                u[k] = s * b[k]
        c = sum(u)
        if c <= 0.0:
            c = 1e-300
        alpha = [v / c for v in u]
        out.append(alpha)
    return out


def hmm_filter_step(alpha, x, params):
    """Advance causal filter by one observation; alpha None means start."""
    pi = params["pi"]
    A = params["A"]
    mu = params["mu"]
    var = params["var"]
    K = len(pi)
    d = len(mu[0])
    logb = _gauss_logb(x, mu, var, d)
    m = max(logb)
    b = [math.exp(v - m) for v in logb]
    if alpha is None:
        u = [pi[k] * b[k] for k in range(K)]
    else:
        u = [0.0] * K
        for k in range(K):
            s = 0.0
            for i in range(K):
                s += alpha[i] * A[i][k]
            u[k] = s * b[k]
    c = sum(u)
    if c <= 0.0:
        c = 1e-300
    return [v / c for v in u]
