"""Causal db4 MODWT scale-energy features (MR-3 / MR-5b definitions)."""
from __future__ import annotations

import math

EPS = 1e-8
DB4_H = [
    0.2303778133088964, 0.7148465705529154, 0.6308807679298587,
    -0.0279837694168599, -0.1870348117190931, 0.0308413818355607,
    0.0328830116668852, -0.0105974017849973,
]
L = len(DB4_H)
RT2 = math.sqrt(2.0)
HT = [v / RT2 for v in DB4_H]
GT = [((-1) ** n) * DB4_H[L - 1 - n] / RT2 for n in range(L)]


def causal_modwt_prefix_sq(x, J):
    """Causal MODWT (db4) pyramid; returns prefix sums of squared details.

    At each level j=1..J: filter V_{j-1} with upsampled high-pass g_j for W_j
    and low-pass h_j for V_j. All filters use past lags t - k*2^(j-1), k>=0,
    zero-padded before t=0. No future data enters W_j[t].
    """
    n = len(x)
    V = list(x)
    max_lag_total = (L - 1) * ((1 << J) - 1)
    prefixes = []
    for j in range(1, J + 1):
        step = 1 << (j - 1)
        maxlag = (L - 1) * step
        W = [0.0] * n
        Vn = [0.0] * n
        h0, h1, h2, h3, h4, h5, h6, h7 = HT
        g0, g1, g2, g3, g4, g5, g6, g7 = GT
        lim = min(maxlag, n)
        for t in range(lim):
            sw = 0.0
            sv = 0.0
            for k in range(L):
                idx = t - k * step
                if idx < 0:
                    break
                vv = V[idx]
                sw += GT[k] * vv
                sv += HT[k] * vv
            W[t] = sw
            Vn[t] = sv
        for t in range(maxlag, n):
            v0 = V[t]; v1 = V[t - step]; v2 = V[t - 2 * step]
            v3 = V[t - 3 * step]; v4 = V[t - 4 * step]; v5 = V[t - 5 * step]
            v6 = V[t - 6 * step]; v7 = V[t - 7 * step]
            W[t] = (g0 * v0 + g1 * v1 + g2 * v2 + g3 * v3
                    + g4 * v4 + g5 * v5 + g6 * v6 + g7 * v7)
            Vn[t] = (h0 * v0 + h1 * v1 + h2 * v2 + h3 * v3
                     + h4 * v4 + h5 * v5 + h6 * v6 + h7 * v7)
        P = [0.0] * (n + 1)
        acc = 0.0
        for t in range(n):
            acc += W[t] * W[t]
            P[t + 1] = acc
        prefixes.append(P)
        V = Vn
    return prefixes, max_lag_total


def wavelet_log_energies(wpref, t, window=96, eps=EPS):
    """Trailing-window log energies lw1..lwJ at interval index t."""
    out = []
    for P in wpref:
        e = (P[t + 1] - P[t + 1 - window]) / window
        out.append(math.log(e + eps))
    return out
