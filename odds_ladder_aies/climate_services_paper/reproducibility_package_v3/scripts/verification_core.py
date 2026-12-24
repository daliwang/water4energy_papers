#!/usr/bin/env python3
"""Pure statistical verification, probabilistic scoring, bootstrap inference,
ordinal regression, Normal-Quantile EMOS, and observational data-parsing core
for Tennessee Valley seasonal-to-annual water-energy outlooks.
"""
from __future__ import annotations

import csv
import json
import math
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
from scipy.optimize import minimize
from scipy.stats import norm

PAPER_ROOT = Path(__file__).resolve().parents[1]
STAGED_DIR = PAPER_ROOT / "data_staged"
OUT_DIR = PAPER_ROOT / "results"

ERA5_EXACT_CSV = STAGED_DIR / "tva_monthly_means_1980_2024.csv"
ERA5_HYDRO_CSV = STAGED_DIR / "era5_tva_monthly_hydro_1980_2025.csv"
DAYMET_CSV = STAGED_DIR / "tva_monthly_means_daymet_1980_2024.csv"
USGS_EXPANDED_CSV = STAGED_DIR / "usgs_tva_expanded_monthly_1980_2024.csv"
ONI_TXT = STAGED_DIR / "oni.ascii.txt"
NAO_TXT = STAGED_DIR / "nao.data"

SEASONS = ("DJF", "MAM", "JJA", "SON")
SEASON_MONTHS = {
    "DJF": [(-1, 12), (0, 1), (0, 2)],
    "MAM": [(0, 3), (0, 4), (0, 5)],
    "JJA": [(0, 6), (0, 7), (0, 8)],
    "SON": [(0, 9), (0, 10), (0, 11)],
}
# Sub-seasonal / issue-date-matched 2- or 3-month windows relative to target year
# (dy, mm) for DJF(target_year) or JJA(target_year)
CUSTOM_WINDOWS = {
    "JAS_prev": [(-1, 7), (-1, 8), (-1, 9)],     # Oct-1 causal for DJF
    "ASO_prev": [(-1, 8), (-1, 9), (-1, 10)],    # Nov-1 causal for DJF
    "SON_prev": [(-1, 9), (-1, 10), (-1, 11)],   # Dec-1 causal for DJF
    "SO_prev": [(-1, 9), (-1, 10)],              # Boundary-free Sep-Oct for DJF (C3)
    "FMA_prev": [(-1, 2), (-1, 3), (-1, 4)],     # May-1 causal for next-winter DJF (L3)
    "MAM_prev": [(-1, 3), (-1, 4), (-1, 5)],     # Jun-1 causal for next-winter DJF (L3)
    "MA_curr": [(0, 3), (0, 4)],                 # Boundary-free Mar-Apr for JJA (C3)
    "MAM_curr": [(0, 3), (0, 4), (0, 5)],        # Jun-1 causal for JJA (L1)
}

USGS_SITES = [
    {"id": "03528000", "short": "Clinch_03528000", "name": "Clinch River above Tazewell, TN", "area_sqmi": 1474.0, "province": "Upper-North (Valley & Ridge)", "hcdn": True, "subbasin": "east"},
    {"id": "03455000", "short": "FrenchBroad_03455000", "name": "French Broad River near Newport, TN", "area_sqmi": 1858.0, "province": "Upper-East (Blue Ridge; min. reg.)", "hcdn": False, "subbasin": "east"},
    {"id": "03497300", "short": "Little_03497300", "name": "Little River above Townsend, TN", "area_sqmi": 106.0, "province": "Upper-East (Blue Ridge / Smokies)", "hcdn": True, "subbasin": "east"},
    {"id": "03531500", "short": "Powell_03531500", "name": "Powell River near Jonesville, VA", "area_sqmi": 319.0, "province": "Upper-North (Valley & Ridge)", "hcdn": True, "subbasin": "east"},
    {"id": "03540500", "short": "Emory_03540500", "name": "Emory River at Oakdale, TN", "area_sqmi": 764.0, "province": "Central (Cumberland Plateau)", "hcdn": True, "subbasin": "central_west"},
    {"id": "03571000", "short": "Sequatchie_03571000", "name": "Sequatchie River near Whitwell, TN", "area_sqmi": 402.0, "province": "South-Central (Sequatchie Valley)", "hcdn": True, "subbasin": "central_west"},
    {"id": "03574500", "short": "PaintRock_03574500", "name": "Paint Rock River near Woodville, AL", "area_sqmi": 320.0, "province": "Southern (AL Highland Rim)", "hcdn": True, "subbasin": "central_west"},
    {"id": "03604000", "short": "Buffalo_03604000", "name": "Buffalo River near Flat Woods, TN", "area_sqmi": 447.0, "province": "Lower-West (Western Highland Rim)", "hcdn": True, "subbasin": "central_west"},
]
AREA_BY_ID = {s["id"]: s["area_sqmi"] for s in USGS_SITES}
CL_GRID = np.round(np.linspace(0.05, 0.95, 19), 3)


# ===========================================================================
# 1. Core Scoring Rules, Gap-Respecting Block Bootstrap & BH-FDR (C5, C9)
# ===========================================================================

def rps_score(y_true: np.ndarray, proba: np.ndarray) -> np.ndarray:
    n, k = proba.shape
    oh = np.zeros((n, k), dtype=np.float64)
    oh[np.arange(n), y_true] = 1.0
    cdf_p = np.cumsum(proba, axis=1)[:, :-1]
    cdf_o = np.cumsum(oh, axis=1)[:, :-1]
    return np.sum((cdf_p - cdf_o) ** 2, axis=1)


def brier_multi_per_sample(y_true: np.ndarray, proba: np.ndarray) -> np.ndarray:
    n, k = proba.shape
    oh = np.zeros((n, k), dtype=np.float64)
    oh[np.arange(n), y_true] = 1.0
    return np.sum((proba - oh) ** 2, axis=1)


def heidke_skill(y_true: np.ndarray, y_pred: np.ndarray, k: int = 3) -> float:
    n = len(y_true)
    if n == 0:
        return float("nan")
    corr = float(np.sum(y_true == y_pred))
    exp = sum(float(np.sum(y_true == c) * np.sum(y_pred == c)) for c in range(k)) / n
    denom = n - exp
    return float((corr - exp) / denom) if abs(denom) > 1e-12 else float("nan")


def contingency_matrix(y_true: np.ndarray, y_pred: np.ndarray, k: int = 3) -> list[list[int]]:
    mat = np.zeros((k, k), dtype=int)
    for yt, yp in zip(y_true, y_pred):
        mat[int(yt), int(yp)] += 1
    return mat.tolist()


def gap_respecting_block_indices(
    years: np.ndarray,
    block_len: int,
    n_boot: int,
    rng: np.random.Generator,
) -> np.ndarray:
    """Moving-block bootstrap strictly respecting missing-year gaps (NO circular wrap, NO gap bridging)."""
    yrs = np.asarray(years, dtype=np.int64)
    n = len(yrs)
    if n == 0:
        return np.zeros((n_boot, 0), dtype=np.int64)
    L = max(1, min(int(block_len), n))
    if L == 1:
        return rng.integers(0, n, size=(n_boot, n))

    # Identify contiguous year runs (yrs[k+1] == yrs[k] + 1)
    breaks = np.where(np.diff(yrs) != 1)[0] + 1
    runs = np.split(np.arange(n, dtype=np.int64), breaks)

    blocks: list[np.ndarray] = []
    for run in runs:
        rlen = len(run)
        if rlen >= L:
            for s in range(0, rlen - L + 1):
                blocks.append(run[s : s + L])
        else:
            # Keep short isolated run intact without bridging gaps
            blocks.append(run)

    # Check if all blocks have length L (fast vectorized path)
    if all(len(b) == L for b in blocks):
        block_arr = np.asarray(blocks, dtype=np.int64)  # (n_blocks, L)
        n_b = len(block_arr)
        n_draw = int(math.ceil(n / L))
        picks = rng.integers(0, n_b, size=(n_boot, n_draw))
        return block_arr[picks].reshape(n_boot, -1)[:, :n]

    # Mixed-length path (when isolated short runs exist): sample blocks proportional to length
    # so every observation maintains balanced inclusion probability without gap-bridging
    b_lens = np.array([len(b) for b in blocks], dtype=np.float64)
    probs = b_lens / b_lens.sum()
    n_b = len(blocks)
    # Pad blocks to max_len and draw enough blocks, then slice cleanly
    out = np.empty((n_boot, n), dtype=np.int64)
    max_draws = n  # guaranteed >= n indices
    picks = rng.choice(n_b, size=(n_boot, max_draws), p=probs)
    # Assemble per draw (fast for n <= 50, n_boot=5000: ~0.04s)
    for b_i in range(n_boot):
        pos = 0
        row = out[b_i]
        for p in picks[b_i]:
            blk = blocks[p]
            take = min(len(blk), n - pos)
            row[pos : pos + take] = blk[:take]
            pos += take
            if pos >= n:
                break
    return out


def murphy_decomposition(y_bin: np.ndarray, p_bin: np.ndarray, n_bins: int = 5) -> dict[str, Any]:
    y = np.asarray(y_bin, dtype=np.float64)
    p = np.clip(np.asarray(p_bin, dtype=np.float64), 0.0, 1.0)
    n = len(y)
    obar = float(np.mean(y))
    unc = obar * (1.0 - obar)
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    rel, res = 0.0, 0.0
    bin_rows = []
    for i in range(n_bins):
        lo, hi = edges[i], edges[i + 1]
        m = (p >= lo) & (p <= hi if i == n_bins - 1 else p < hi)
        nk = int(np.sum(m))
        if nk == 0:
            continue
        pk = float(np.mean(p[m]))
        ok = float(np.mean(y[m]))
        rel += (nk / n) * (pk - ok) ** 2
        res += (nk / n) * (ok - obar) ** 2
        bin_rows.append({"bin_lo": round(lo, 2), "bin_hi": round(hi, 2), "n": nk, "mean_p": round(pk, 4), "obs_freq": round(ok, 4)})
    bs = float(np.mean((p - y) ** 2))
    return {
        "bs": round(bs, 5),
        "reliability": round(float(rel), 5),
        "resolution": round(float(res), 5),
        "uncertainty": round(float(unc), 5),
        "obs_base_rate": round(obar, 4),
        "bins": bin_rows,
    }


def cost_loss_rev_bootstrapped(
    y_bin: np.ndarray,
    p_bin: np.ndarray,
    idx: np.ndarray,
    cl_grid: np.ndarray = CL_GRID,
) -> dict[str, Any]:
    """Richardson (2000) REV with full block-bootstrap 95% CIs at every C/L and integrated positive REV (C9)."""
    y = np.asarray(y_bin, dtype=np.float64)
    p = np.asarray(p_bin, dtype=np.float64)
    m_cl = len(cl_grid)

    # Point curve
    s = float(np.mean(y))
    act_pt = (p[:, None] >= cl_grid[None, :]).astype(np.float64)  # (N, M)
    e_fcst_pt = np.mean(act_pt * cl_grid[None, :] + (1.0 - act_pt) * y[:, None], axis=0)
    e_clim_pt = np.minimum(cl_grid, s)
    e_perf_pt = cl_grid * s
    denom_pt = e_clim_pt - e_perf_pt
    rev_pt = np.where(denom_pt > 1e-12, (e_clim_pt - e_fcst_pt) / np.where(denom_pt > 1e-12, denom_pt, 1.0), np.nan)

    # Vectorized bootstrap: (n_boot, N)
    yb = y[idx]  # (B, N)
    sb = np.mean(yb, axis=1, keepdims=True)  # (B, 1)
    # Per-sample loss matrix L[i, j] = alpha_j * act_ij + (1 - act_ij) * y_i
    loss_mat = act_pt * cl_grid[None, :] + (1.0 - act_pt) * y[:, None]  # (N, M)
    # Bootstrap mean forecast loss: (B, M) via chunked indexing to keep RAM small
    n_boot = idx.shape[0]
    e_fcst_b = np.empty((n_boot, m_cl), dtype=np.float64)
    chunk = 1000
    for c0 in range(0, n_boot, chunk):
        c1 = min(n_boot, c0 + chunk)
        e_fcst_b[c0:c1] = np.mean(loss_mat[idx[c0:c1]], axis=1)

    e_clim_b = np.minimum(cl_grid[None, :], sb)
    e_perf_b = cl_grid[None, :] * sb
    denom_b = e_clim_b - e_perf_b
    valid_b = denom_b > 1e-12
    rev_b = np.where(valid_b, (e_clim_b - e_fcst_b) / np.where(valid_b, denom_b, 1.0), np.nan)

    ci_lo = np.nanpercentile(rev_b, 2.5, axis=0)
    ci_hi = np.nanpercentile(rev_b, 97.5, axis=0)
    sig_pos_mask = np.isfinite(ci_lo) & (ci_lo > 0.0)
    sig_cls = [round(float(cl_grid[j]), 3) for j in range(m_cl) if sig_pos_mask[j]]

    # Integrated positive REV over [0.05, 0.95] (trapezoidal integral of max(0, REV))
    step = float(cl_grid[1] - cl_grid[0])
    pos_pt = np.where(np.isfinite(rev_pt), np.maximum(0.0, rev_pt), 0.0)
    irev_pt = float(np.trapezoid(pos_pt, cl_grid))
    pos_b = np.where(np.isfinite(rev_b), np.maximum(0.0, rev_b), 0.0)
    irev_b = np.trapezoid(pos_b, cl_grid, axis=1)
    irev_lo, irev_hi = np.percentile(irev_b, [2.5, 97.5])

    # REV_max point + bootstrap CI (also REV at fixed base-rate alpha=0.35)
    finite_pt = np.isfinite(rev_pt)
    rev_max_pt = float(np.nanmax(rev_pt)) if np.any(finite_pt) else float("nan")
    has_fin_b = np.any(np.isfinite(rev_b), axis=1)
    if np.any(has_fin_b):
        rev_max_b = np.nanmax(rev_b[has_fin_b], axis=1)
        rm_lo, rm_hi = np.nanpercentile(rev_max_b, [2.5, 97.5])
    else:
        rm_lo, rm_hi = float("nan"), float("nan")

    idx_br = int(np.argmin(np.abs(cl_grid - (1.0 / 3.0))))
    rev_br_pt = float(rev_pt[idx_br])
    rev_br_lo, rev_br_hi = float(ci_lo[idx_br]), float(ci_hi[idx_br])

    return {
        "cl_grid": [round(float(x), 3) for x in cl_grid],
        "rev": [round(float(x), 4) if np.isfinite(x) else None for x in rev_pt],
        "ci_lo": [round(float(x), 4) if np.isfinite(x) else None for x in ci_lo],
        "ci_hi": [round(float(x), 4) if np.isfinite(x) else None for x in ci_hi],
        "rev_max": round(rev_max_pt, 4),
        "rev_max_ci": [round(float(rm_lo), 4), round(float(rm_hi), 4)],
        "rev_at_third": round(rev_br_pt, 4),
        "rev_at_third_ci": [round(rev_br_lo, 4), round(rev_br_hi, 4)],
        "integrated_pos_rev": round(irev_pt, 4),
        "integrated_pos_rev_ci": [round(float(irev_lo), 4), round(float(irev_hi), 4)],
        "sig_pos_cl_points": sig_cls,
        "sig_pos_cl_range": [sig_cls[0], sig_cls[-1]] if sig_cls else [],
        "positive_cl_fraction": round(float(np.mean(rev_pt[finite_pt] > 0.0)), 4) if np.any(finite_pt) else 0.0,
    }


def reservoir_3cat_utility(
    y_true: np.ndarray,
    proba: np.ndarray,
    ref_proba: np.ndarray,
    idx: np.ndarray,
) -> dict[str, Any]:
    """3-category asymmetric multipurpose reservoir utility matrix (C9).

    States y in {0=Dry, 1=Normal, 2=Wet}.
    Actions a in {0=Conserve (hedge refill deficit), 1=Standard guide curve, 2=Pre-drawdown (hedge flood spill)}.
    Loss matrix L[action, state] normalized to flood-spill loss = 1.0:
      - Standard (a=1):  [0.55 (refill deficit), 0.00, 1.00 (flood spill)]
      - Conserve (a=0):  [0.20 (mitigated dry),  0.12 (cost), 1.30 (extra spill penalty if wet!)]
      - Drawdown (a=2):  [0.95 (worsened refill!), 0.18 (lost head), 0.30 (mitigated flood)]
    Evaluates Bayes-optimal expected loss reduction relative to climatological action and perfect info.
    """
    L = np.array([
        [0.20, 0.12, 1.30],  # a=0 Conserve
        [0.55, 0.00, 1.00],  # a=1 Standard
        [0.95, 0.18, 0.30],  # a=2 Drawdown
    ], dtype=np.float64)

    def _eval(p_mat: np.ndarray, y_vec: np.ndarray) -> np.ndarray:
        exp_loss = p_mat @ L.T  # (N, 3)
        act = np.argmin(exp_loss, axis=1)
        return L[act, y_vec]

    loss_f = _eval(proba, y_true)
    loss_r = _eval(ref_proba, y_true)
    loss_perf = np.min(L[:, y_true], axis=0)

    def _val(lf: np.ndarray, lr: np.ndarray, lp: np.ndarray) -> float:
        den = float(np.mean(lr) - np.mean(lp))
        return float((np.mean(lr) - np.mean(lf)) / den) if den > 1e-12 else float("nan")

    pt = _val(loss_f, loss_r, loss_perf)
    mf = np.mean(loss_f[idx], axis=1)
    mr = np.mean(loss_r[idx], axis=1)
    mp = np.mean(loss_perf[idx], axis=1)
    den = mr - mp
    vb = np.where(den > 1e-12, (mr - mf) / np.where(den > 1e-12, den, 1.0), np.nan)
    vb = vb[np.isfinite(vb)]
    lo, hi = np.percentile(vb, [2.5, 97.5])
    act_counts = np.bincount(np.argmin(proba @ L.T, axis=1), minlength=3).tolist()
    return {
        "rev_3cat": round(pt, 4),
        "ci_lo": round(float(lo), 4),
        "ci_hi": round(float(hi), 4),
        "sig_pos_95": bool(lo > 0.0),
        "mean_loss_fcst": round(float(np.mean(loss_f)), 4),
        "mean_loss_clim": round(float(np.mean(loss_r)), 4),
        "action_counts_conserve_std_drawdown": act_counts,
    }


def bootstrap_skill_ci(
    years: np.ndarray,
    y_true: np.ndarray,
    proba: np.ndarray,
    ref_proba: np.ndarray,
    *,
    block_len: int = 2,
    n_boot: int = 5000,
    seed: int = 2026,
    include_rev: bool = True,
) -> dict[str, Any]:
    n = len(y_true)
    rng = np.random.default_rng(seed)
    idx = gap_respecting_block_indices(years, block_len, n_boot, rng)

    rps_f = rps_score(y_true, proba)
    rps_r = rps_score(y_true, ref_proba)
    bs_f = brier_multi_per_sample(y_true, proba)
    bs_r = brier_multi_per_sample(y_true, ref_proba)

    y_low = (y_true == 0).astype(np.float64)
    y_hi = (y_true == 2).astype(np.float64)
    bs_lo_f = (proba[:, 0] - y_low) ** 2
    bs_lo_r = (ref_proba[:, 0] - y_low) ** 2
    bs_hi_f = (proba[:, 2] - y_hi) ** 2
    bs_hi_r = (ref_proba[:, 2] - y_hi) ** 2

    def _boot_ss(lf: np.ndarray, lr: np.ndarray) -> dict[str, Any]:
        pt = 1.0 - float(np.mean(lf)) / float(np.mean(lr)) if np.mean(lr) > 1e-12 else float("nan")
        mf = np.mean(lf[idx], axis=1)
        mr = np.mean(lr[idx], axis=1)
        valid = mr > 1e-12
        ss = np.where(valid, 1.0 - mf / np.where(valid, mr, 1.0), np.nan)
        ss = ss[np.isfinite(ss)]
        lo, hi = np.percentile(ss, [2.5, 97.5])
        p_gt0 = float(np.mean(ss <= 0.0))
        p_two = float(min(1.0, 2.0 * min(np.mean(ss <= 0.0), np.mean(ss >= 0.0))))
        return {
            "point": round(float(pt), 4),
            "ci_lo": round(float(lo), 4),
            "ci_hi": round(float(hi), 4),
            "p_one_sided": round(p_gt0, 4),
            "p_two_sided": round(p_two, 4),
            "sig_pos_95": bool(lo > 0.0),
        }

    pred = np.argmax(proba, axis=1)
    out: dict[str, Any] = {
        "n": int(n),
        "rps_mean": round(float(np.mean(rps_f)), 5),
        "rps_ref_mean": round(float(np.mean(rps_r)), 5),
        "bs_mean": round(float(np.mean(bs_f)), 5),
        "rpss": _boot_ss(rps_f, rps_r),
        "bss_multi": _boot_ss(bs_f, bs_r),
        "bss_low": _boot_ss(bs_lo_f, bs_lo_r),
        "bss_high": _boot_ss(bs_hi_f, bs_hi_r),
        "hit": round(float(np.mean(pred == y_true)), 4),
        "heidke": round(heidke_skill(y_true, pred), 4),
        "contingency": contingency_matrix(y_true, pred),
        "murphy_low": murphy_decomposition(y_low, proba[:, 0]),
        "murphy_high": murphy_decomposition(y_hi, proba[:, 2]),
    }
    if include_rev:
        out["rev_low"] = cost_loss_rev_bootstrapped(y_low, proba[:, 0], idx)
        out["rev_high"] = cost_loss_rev_bootstrapped(y_hi, proba[:, 2], idx)
        out["reservoir_3cat"] = reservoir_3cat_utility(y_true, proba, ref_proba, idx)
    return out


def paired_bootstrap_diff(
    years: np.ndarray,
    y_true: np.ndarray,
    proba_a: np.ndarray,
    proba_b: np.ndarray,
    ref_proba: np.ndarray,
    *,
    block_len: int = 2,
    n_boot: int = 5000,
    seed: int = 2027,
) -> dict[str, float]:
    rng = np.random.default_rng(seed)
    idx = gap_respecting_block_indices(years, block_len, n_boot, rng)
    rps_a = rps_score(y_true, proba_a)
    rps_b = rps_score(y_true, proba_b)
    rps_r = rps_score(y_true, ref_proba)
    mean_r = float(np.mean(rps_r))
    d_pt = (float(np.mean(rps_b)) - float(np.mean(rps_a))) / max(mean_r, 1e-12)
    mr = np.mean(rps_r[idx], axis=1)
    d_b = (np.mean(rps_b[idx], axis=1) - np.mean(rps_a[idx], axis=1)) / np.maximum(mr, 1e-12)
    lo, hi = np.percentile(d_b, [2.5, 97.5])
    p_two = float(min(1.0, 2.0 * min(np.mean(d_b <= 0.0), np.mean(d_b >= 0.0))))
    p_one = float(np.mean(d_b <= 0.0))
    return {
        "delta_rpss": round(float(d_pt), 4),
        "ci_lo": round(float(lo), 4),
        "ci_hi": round(float(hi), 4),
        "p_two_sided": round(p_two, 4),
        "p_one_sided": round(p_one, 4),
    }


def bootstrap_corr_ci(
    years: np.ndarray,
    x: np.ndarray,
    y: np.ndarray,
    *,
    block_len: int = 2,
    n_boot: int = 5000,
    seed: int = 2028,
) -> dict[str, Any]:
    yrs = np.asarray(years, dtype=np.int64)
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    m = np.isfinite(x) & np.isfinite(y)
    yrs, x, y = yrs[m], x[m], y[m]
    n = len(x)
    if n < 5 or np.std(x) < 1e-12 or np.std(y) < 1e-12:
        return {"n": int(n), "r": float("nan"), "ci_lo": float("nan"), "ci_hi": float("nan"), "p_two_sided": 1.0, "p_one_sided": 1.0}
    r0 = float(np.corrcoef(x, y)[0, 1])
    rng = np.random.default_rng(seed)
    idx = gap_respecting_block_indices(yrs, block_len, n_boot, rng)
    xb = x[idx] - np.mean(x[idx], axis=1, keepdims=True)
    yb = y[idx] - np.mean(y[idx], axis=1, keepdims=True)
    den = np.sqrt(np.sum(xb * xb, axis=1) * np.sum(yb * yb, axis=1))
    rb = np.where(den > 1e-12, np.sum(xb * yb, axis=1) / np.maximum(den, 1e-12), np.nan)
    rb = rb[np.isfinite(rb)]
    lo, hi = np.percentile(rb, [2.5, 97.5])
    p_two = float(min(1.0, 2.0 * min(np.mean(rb <= 0.0), np.mean(rb >= 0.0))))
    p_one = float(np.mean(rb <= 0.0))
    return {
        "n": int(n),
        "r": round(r0, 4),
        "ci_lo": round(float(lo), 4),
        "ci_hi": round(float(hi), 4),
        "p_two_sided": round(p_two, 4),
        "p_one_sided": round(p_one, 4),
    }


def bh_fdr(p_values: list[float]) -> list[float]:
    """Exact Benjamini-Hochberg FDR q-values."""
    m = len(p_values)
    if m == 0:
        return []
    p = np.asarray(p_values, dtype=np.float64)
    order = np.argsort(p)
    q = np.empty(m, dtype=np.float64)
    prev = 1.0
    for rank_rev in range(m - 1, -1, -1):
        idx_orig = order[rank_rev]
        val = p[idx_orig] * m / (rank_rev + 1)
        prev = min(prev, val)
        q[idx_orig] = min(1.0, prev)
    return [round(float(x), 4) for x in q]


def strip_oof(d: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in d.items() if not k.startswith("oof_")}


# ===========================================================================
# 2. Data Parsers + Causal Trailing-Window Niño-3.4 (C7)
# ===========================================================================

def parse_oni_cpc(path: Path) -> tuple[dict[tuple[int, str], float], dict[tuple[int, str], float]]:
    """Return (centered_cpc_oni, causal_trailing30_nino34_anom) keyed by (year, 3mo_token)."""
    centered: dict[tuple[int, str], float] = {}
    totals: dict[tuple[int, str], float] = {}
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        parts = line.split()
        if len(parts) < 4:
            continue
        try:
            seas = parts[0].upper()
            yr = int(parts[1])
            tot = float(parts[2])
            anom = float(parts[3])
        except ValueError:
            continue
        if abs(anom) < 50.0:
            centered[(yr, seas)] = anom
            totals[(yr, seas)] = tot

    # Strictly causal trailing 30-year Niño-3.4 anomaly: TOTAL(y, s) - mean(TOTAL(y-30..y-1, s))
    causal: dict[tuple[int, str], float] = {}
    for (yr, seas), tot in totals.items():
        hist = [totals[(hy, seas)] for hy in range(yr - 30, yr) if (hy, seas) in totals]
        if len(hist) >= 20:
            causal[(yr, seas)] = float(tot - np.mean(hist))
    return centered, causal


def parse_psl_matrix(path: Path) -> dict[tuple[int, int], float]:
    records: dict[tuple[int, int], float] = {}
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        parts = line.split()
        if len(parts) != 13:
            continue
        try:
            yr = int(parts[0])
            vals = [float(x) for x in parts[1:]]
        except ValueError:
            continue
        if not (1850 <= yr <= 2030):
            continue
        for m, v in enumerate(vals, 1):
            if abs(v) < 90.0:
                records[(yr, m)] = v
    return records


def load_monthly_csv(path: Path) -> dict[str, dict[tuple[int, int], float]]:
    cols: dict[str, dict[tuple[int, int], float]] = defaultdict(dict)
    with path.open("r", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            ym = row["month"].strip()
            yr, mm = int(ym[:4]), int(ym[5:7])
            for k, v in row.items():
                if k == "month" or v is None or v.strip() == "":
                    continue
                try:
                    fv = float(v)
                    if np.isfinite(fv):
                        cols[k][(yr, mm)] = fv
                except ValueError:
                    continue
    return dict(cols)


def compute_window_map(
    monthly_map: dict[tuple[int, int], float],
    window_spec: list[tuple[int, int]],
    y0: int = 1980,
    y1: int = 2025,
) -> dict[int, float]:
    out: dict[int, float] = {}
    for yr in range(y0, y1 + 1):
        vals = []
        ok = True
        for dy, mm in window_spec:
            key = (yr + dy, mm)
            if key not in monthly_map or not np.isfinite(monthly_map[key]):
                ok = False
                break
            vals.append(monthly_map[key])
        if ok:
            out[yr] = float(np.mean(vals))
    return out


def compute_seasonal_map(
    monthly_map: dict[tuple[int, int], float],
    season: str,
    y0: int = 1980,
    y1: int = 2025,
) -> dict[int, float]:
    return compute_window_map(monthly_map, SEASON_MONTHS[season], y0, y1)


def shift_season(target_season: str, target_year: int, lead_seasons: int) -> tuple[int, str]:
    idx_t = SEASONS.index(target_season)
    total = target_year * 4 + idx_t - lead_seasons
    return total // 4, SEASONS[total % 4]


# ===========================================================================
# 3. Models: Ordinal Proportional-Odds Logistic, Legacy Multinomial,
#    Exact Normal-Quantile EMOS, & M_i/Spread-Aware EMOS (C1, C5, C6)
# ===========================================================================

def _sigmoid(z: np.ndarray) -> np.ndarray:
    return np.where(z >= 0, 1.0 / (1.0 + np.exp(-np.clip(z, -40, 40))), np.exp(np.clip(z, -40, 40)) / (1.0 + np.exp(np.clip(z, -40, 40))))


def _ordinal_proba(X_std: np.ndarray, w: np.ndarray, a0: float, delta: float) -> np.ndarray:
    a1 = a0 + math.exp(float(np.clip(delta, -15.0, 10.0)))
    lin = X_std @ w
    F0 = _sigmoid(a0 - lin)
    F1 = _sigmoid(a1 - lin)
    p0 = np.clip(F0, 1e-12, 1.0)
    p1 = np.clip(F1 - F0, 1e-12, 1.0)
    p2 = np.clip(1.0 - F1, 1e-12, 1.0)
    P = np.column_stack([p0, p1, p2])
    return P / P.sum(axis=1, keepdims=True)


def _fit_ordinal_l2(
    X_std: np.ndarray,
    y: np.ndarray,
    C: float,
    x0: np.ndarray | None = None,
) -> tuple[np.ndarray, float, float]:
    """L2-regularized proportional-odds cumulative logit model for 3 ordered terciles."""
    n, d = X_std.shape
    inv_C = 1.0 / max(C, 1e-8)
    m0 = (y == 0).astype(np.float64)
    m1 = (y == 1).astype(np.float64)
    m2 = (y == 2).astype(np.float64)

    def loss_and_grad(params: np.ndarray) -> tuple[float, np.ndarray]:
        w = params[:d]
        a0 = float(params[d])
        delta = float(np.clip(params[d + 1], -15.0, 10.0))
        gap = math.exp(delta)
        a1 = a0 + gap
        lin = X_std @ w
        F0 = _sigmoid(a0 - lin)
        F1 = _sigmoid(a1 - lin)
        dF0 = F0 * (1.0 - F0)
        dF1 = F1 * (1.0 - F1)
        p0 = np.clip(F0, 1e-15, 1.0)
        p1 = np.clip(F1 - F0, 1e-15, 1.0)
        p2 = np.clip(1.0 - F1, 1e-15, 1.0)

        nll = -float(np.sum(m0 * np.log(p0) + m1 * np.log(p1) + m2 * np.log(p2)))
        reg = 0.5 * inv_C * float(np.dot(w, w))

        # d(nll)/dF0 and d(nll)/dF1
        gF0 = -m0 / p0 + m1 / p1
        gF1 = -m1 / p1 + m2 / p2
        g_z0 = gF0 * dF0  # d(nll)/d(a0 - lin)
        g_z1 = gF1 * dF1  # d(nll)/d(a1 - lin)

        gw = -(X_std.T @ (g_z0 + g_z1)) + inv_C * w
        ga0 = float(np.sum(g_z0 + g_z1))
        gdelta = float(np.sum(g_z1) * gap)
        return nll + reg, np.concatenate([gw, [ga0, gdelta]])

    if x0 is None:
        init = np.zeros(d + 2, dtype=np.float64)
        init[d] = -0.6931      # logit(1/3)
        init[d + 1] = 0.3266   # log(logit(2/3) - logit(1/3)) = log(1.3863)
    else:
        init = x0
    res = minimize(loss_and_grad, init, jac=True, method="L-BFGS-B", options={"gtol": 1e-5, "ftol": 1e-9})
    return res.x[:d], float(res.x[d]), float(res.x[d + 1])


def fit_predict_ordinal_logistic(
    years_tr: np.ndarray,
    X_tr: np.ndarray,
    y_tr: np.ndarray,
    X_te: np.ndarray,
    *,
    purge_years: int = 1,
    C_grid: tuple[float, ...] = (0.05, 0.2, 1.0, 3.0),
) -> np.ndarray:
    """Ordinal proportional-odds logistic with PURGED inner LOO-CV & inner-fold scaling (C1, C5)."""
    n_tr = len(y_tr)
    best_C, best_rps = C_grid[0], float("inf")

    # Precompute outer standardized features for warm-start only
    mu_o = np.mean(X_tr, axis=0, keepdims=True)
    sd_o = np.std(X_tr, axis=0, keepdims=True)
    sd_o = np.where(sd_o < 1e-8, 1.0, sd_o)
    Xt_o = (X_tr - mu_o) / sd_o
    Xs_o = (X_te - mu_o) / sd_o

    best_params: tuple[np.ndarray, float, float] | None = None
    inner_folds = np.array_split(np.arange(n_tr), min(5, max(2, n_tr // 4)))
    for C in C_grid:
        w_f, a0_f, d_f = _fit_ordinal_l2(Xt_o, y_tr, C=C)
        x_warm = np.concatenate([w_f, [a0_f, d_f]])
        oof = np.zeros((n_tr, 3), dtype=np.float64)
        ok = True
        for val_idx in inner_folds:
            v_min, v_max = int(years_tr[val_idx[0]]), int(years_tr[val_idx[-1]])
            # Strict 1-year purge in inner blocked CV!
            m = (years_tr < v_min - purge_years) | (years_tr > v_max + purge_years)
            if int(np.sum(m)) < 6 or len(np.unique(y_tr[m])) < 3:
                ok = False
                break
            # Fold-internal standardization strictly inside inner training split
            mu_i = np.mean(X_tr[m], axis=0, keepdims=True)
            sd_i = np.std(X_tr[m], axis=0, keepdims=True)
            sd_i = np.where(sd_i < 1e-8, 1.0, sd_i)
            X_in = (X_tr[m] - mu_i) / sd_i
            X_val = (X_tr[val_idx] - mu_i) / sd_i
            w, a0, dl = _fit_ordinal_l2(X_in, y_tr[m], C=C, x0=x_warm)
            oof[val_idx] = _ordinal_proba(X_val, w, a0, dl)
        if not ok:
            continue
        score = float(np.mean(rps_score(y_tr, oof)))
        if score < best_rps:
            best_rps = score
            best_C = C
            best_params = (w_f, a0_f, d_f)

    if best_params is None:
        best_params = _fit_ordinal_l2(Xt_o, y_tr, C=best_C)
    w, a0, dl = best_params
    return _ordinal_proba(Xs_o, w, a0, dl)


def _softmax(Z: np.ndarray) -> np.ndarray:
    Z = Z - np.max(Z, axis=1, keepdims=True)
    E = np.exp(Z)
    return E / np.sum(E, axis=1, keepdims=True)


def _fit_multinomial_l2(X_std: np.ndarray, y: np.ndarray, C: float, x0: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    n, d = X_std.shape
    Y = np.zeros((n, 3), dtype=np.float64)
    Y[np.arange(n), y] = 1.0
    inv_C = 1.0 / max(C, 1e-8)

    def fg(params: np.ndarray) -> tuple[float, np.ndarray]:
        W = params[: 3 * d].reshape(d, 3)
        b = params[3 * d :].reshape(1, 3)
        P = _softmax(X_std @ W + b)
        nll = -float(np.sum(Y * np.log(np.clip(P, 1e-15, 1.0))))
        reg = 0.5 * inv_C * float(np.sum(W * W))
        diff = P - Y
        return nll + reg, np.concatenate([(X_std.T @ diff + inv_C * W).ravel(), np.sum(diff, axis=0)])

    init = np.zeros(3 * d + 3, dtype=np.float64) if x0 is None else x0
    res = minimize(fg, init, jac=True, method="L-BFGS-B", options={"gtol": 1e-5, "ftol": 1e-9})
    return res.x[: 3 * d].reshape(d, 3), res.x[3 * d :].reshape(1, 3)


def fit_predict_multinomial_legacy(
    years_tr: np.ndarray,
    X_tr: np.ndarray,
    y_tr: np.ndarray,
    X_te: np.ndarray,
    *,
    purge_years: int = 1,
    C_grid: tuple[float, ...] = (0.05, 0.2, 1.0, 3.0),
) -> np.ndarray:
    """Unordered multinomial logistic (used strictly as C1 diagnostic contrast)."""
    mu_o = np.mean(X_tr, axis=0, keepdims=True)
    sd_o = np.where(np.std(X_tr, axis=0, keepdims=True) < 1e-8, 1.0, np.std(X_tr, axis=0, keepdims=True))
    Xt_o, Xs_o = (X_tr - mu_o) / sd_o, (X_te - mu_o) / sd_o
    n_tr = len(y_tr)
    best_C, best_rps, best_wb = C_grid[0], float("inf"), None
    for C in C_grid:
        Wf, bf = _fit_multinomial_l2(Xt_o, y_tr, C=C)
        x_w = np.concatenate([Wf.ravel(), bf.ravel()])
        oof = np.zeros((n_tr, 3), dtype=np.float64)
        ok = True
        for i in range(n_tr):
            m = np.abs(years_tr - years_tr[i]) > purge_years
            if int(np.sum(m)) < 6 or len(np.unique(y_tr[m])) < 3:
                ok = False
                break
            mu_i = np.mean(X_tr[m], axis=0, keepdims=True)
            sd_i = np.where(np.std(X_tr[m], axis=0, keepdims=True) < 1e-8, 1.0, np.std(X_tr[m], axis=0, keepdims=True))
            W, b = _fit_multinomial_l2((X_tr[m] - mu_i) / sd_i, y_tr[m], C=C, x0=x_w)
            oof[i] = _softmax(((X_tr[i : i + 1] - mu_i) / sd_i) @ W + b)[0]
        if not ok:
            continue
        sc = float(np.mean(rps_score(y_tr, oof)))
        if sc < best_rps:
            best_rps, best_C, best_wb = sc, C, (Wf, bf)
    if best_wb is None:
        best_wb = _fit_multinomial_l2(Xt_o, y_tr, C=best_C)
    return _softmax(Xs_o @ best_wb[0] + best_wb[1])


def _normal_quantile_scores(y_tr: np.ndarray) -> np.ndarray:
    n = len(y_tr)
    order = np.argsort(y_tr, kind="mergesort")
    ranks = np.empty(n, dtype=np.float64)
    ranks[order] = np.arange(1, n + 1, dtype=np.float64)
    z = norm.ppf((ranks - 0.5) / n)
    return (z - float(np.mean(z))) / max(float(np.std(z)), 1e-12)


def fit_predict_nq_emos(
    years_tr: np.ndarray,
    fcst_tr: np.ndarray,
    y_anom_tr: np.ndarray,
    fcst_te: np.ndarray,
    *,
    non_negative: bool = True,
    lam_grid: tuple[float, ...] = (1.0, 3.0, 10.0, 30.0),
    purge_years: int = 1,
    M_tr: np.ndarray | None = None,
    M_te: np.ndarray | None = None,
    S2_tr: np.ndarray | None = None,
    S2_te: np.ndarray | None = None,
) -> np.ndarray:
    """Normal-Quantile EMOS with exact (1/3,1/3,1/3) b=0 invariance, purged inner-CV lambda,
    and optional M_i / ensemble-spread heteroscedastic calibration (C5, C6).

    When M_tr and S2_tr are provided (heterogeneous multi-model ensemble sizes M_i):
      - Estimates unbiased within-year noise variance sigma_noise^2 from training member spreads S2_tr
      - Computes year-specific signal-to-noise reliability weight w_i = s_sig^2 / (s_sig^2 + s_noise^2 / M_i)
        and precision-scaled predictive anomaly so noisy M=3 means are properly damped instead of
        issuing 2.3x-4.5x overconfident probabilities!
      - Predictive variance combines base residual variance + heteroscedastic sampling uncertainty
        proportional to s_noise^2 / M_i (capped cleanly so b=0 reduces identically to (1/3, 1/3, 1/3)).
    """
    f_tr = np.asarray(fcst_tr, dtype=np.float64)
    y_tr = np.asarray(y_anom_tr, dtype=np.float64)
    f_te = np.asarray(fcst_te, dtype=np.float64)
    zq1 = float(norm.ppf(1.0 / 3.0))
    zq2 = float(norm.ppf(2.0 / 3.0))

    def _fit_pred(
        ftr: np.ndarray,
        ytr: np.ndarray,
        fte: np.ndarray,
        lam: float,
        mtr: np.ndarray | None,
        mte: np.ndarray | None,
        s2tr: np.ndarray | None,
        s2te: np.ndarray | None,
    ) -> np.ndarray:
        z_y = _normal_quantile_scores(ytr)
        f_mu = float(np.mean(ftr))
        f_var_raw = float(np.var(ftr, ddof=1)) if len(ftr) > 1 else 1.0
        f_sd = math.sqrt(max(f_var_raw, 1e-12))

        if mtr is not None and mte is not None and s2tr is not None and s2te is not None:
            # Unbiased ANOVA signal/noise separation on training fold
            s2_noise = float(np.mean(s2tr))
            mean_inv_m = float(np.mean(1.0 / np.maximum(mtr, 1.0)))
            s2_sig = max(f_var_raw - s2_noise * mean_inv_m, 0.05 * f_var_raw)
            # Reliability factor per occasion i: damp noisy small-M means!
            rel_tr = s2_sig / (s2_sig + s2_noise / np.maximum(mtr, 1.0))
            rel_te = s2_sig / (s2_sig + s2_noise / np.maximum(mte, 1.0))
            # Scale standardized anomaly by reliability weight (centered)
            x_tr = rel_tr * (ftr - f_mu) / f_sd
            x_te = rel_te * (fte - f_mu) / f_sd
            # Precision weights in WLS (higher M_i carries slightly cleaner signal)
            w_tr = np.sqrt(rel_tr)
            wx_tr = w_tr * x_tr
            wy_tr = w_tr * z_y
            b_hat = float(np.dot(wx_tr, wy_tr) / (np.dot(wx_tr, wx_tr) + lam))
            b = max(0.0, b_hat) if non_negative else b_hat
            if b == 0.0:
                return np.full((len(fte), 3), 1.0 / 3.0, dtype=np.float64)
            # Residual variance + M_i-dependent excess noise penalty
            resid = z_y - b * x_tr
            base_var = max(float(np.mean(resid ** 2)), 0.0625)
            # Extra predictive variance when M_te < mean(M_tr) or spread S2_te > mean(S2_tr)
            extra_te = np.maximum(0.0, (s2te / np.maximum(mte, 1.0) - s2_noise * mean_inv_m) / max(f_var_raw, 1e-12))
            sigma_te = np.sqrt(np.maximum(base_var + (b ** 2) * extra_te, 0.0625))
            mu_te = b * x_te
        else:
            fz_tr = (ftr - f_mu) / f_sd
            fz_te = (fte - f_mu) / f_sd
            b_hat = float(np.dot(fz_tr, z_y) / (np.dot(fz_tr, fz_tr) + lam))
            b = max(0.0, b_hat) if non_negative else b_hat
            if b == 0.0:
                return np.full((len(fte), 3), 1.0 / 3.0, dtype=np.float64)
            resid = z_y - b * fz_tr
            sigma_te = np.full(len(fte), max(float(np.sqrt(np.mean(resid ** 2))), 0.25), dtype=np.float64)
            mu_te = b * fz_te

        p0 = norm.cdf((zq1 - mu_te) / sigma_te)
        p2 = 1.0 - norm.cdf((zq2 - mu_te) / sigma_te)
        p1 = np.clip(1.0 - p0 - p2, 0.0, 1.0)
        proba = np.clip(np.column_stack([p0, p1, p2]), 1e-6, 1.0)
        proba /= proba.sum(axis=1, keepdims=True)
        return proba

    # Select lambda via purged 5-fold blocked inner CV minimizing RPS on exact training terciles
    if len(lam_grid) > 1 and len(y_tr) >= 12:
        q1_o, q2_o = np.percentile(y_tr, [100.0 / 3.0, 200.0 / 3.0])
        y_lab_o = np.ones(len(y_tr), dtype=np.int64)
        y_lab_o[y_tr < q1_o] = 0
        y_lab_o[y_tr > q2_o] = 2
        best_lam, best_rps = lam_grid[0], float("inf")
        in_folds = np.array_split(np.arange(len(y_tr)), 5)
        for lam in lam_grid:
            oof = np.zeros((len(y_tr), 3), dtype=np.float64)
            ok = True
            for v_idx in in_folds:
                v_min, v_max = int(years_tr[v_idx[0]]), int(years_tr[v_idx[-1]])
                m = (years_tr < v_min - purge_years) | (years_tr > v_max + purge_years)
                if int(np.sum(m)) < 8:
                    ok = False
                    break
                oof[v_idx] = _fit_pred(
                    f_tr[m], y_tr[m], f_tr[v_idx], lam,
                    M_tr[m] if M_tr is not None else None,
                    M_tr[v_idx] if M_tr is not None else None,
                    S2_tr[m] if S2_tr is not None else None,
                    S2_tr[v_idx] if S2_tr is not None else None,
                )
            if not ok:
                continue
            sc = float(np.mean(rps_score(y_lab_o, oof)))
            if sc < best_rps:
                best_rps = sc
                best_lam = lam
    else:
        best_lam = lam_grid[0]

    return _fit_pred(f_tr, y_tr, f_te, best_lam, M_tr, M_te, S2_tr, S2_te)


# ===========================================================================
# 4. Fold Labels, Blocked CV (with symmetric XY detrending), & Causal Expanding CV
# ===========================================================================

def make_fold_labels_and_X(
    years: np.ndarray,
    X_raw: np.ndarray,
    y_raw: np.ndarray,
    tr_mask: np.ndarray,
    *,
    regime: str = "frozen",
) -> tuple[np.ndarray, np.ndarray, np.ndarray, tuple[float, float]]:
    """Build fold-internal anomalies & tercile labels.

    Regimes:
      - 'frozen': subtract training-fold mean of y; keep X raw.
      - 'detrended_y': linearly detrend y on training fold; keep X raw (legacy v1 behavior).
      - 'detrended_xy': symmetrically linearly detrend BOTH X and y on training fold (C2 fix!).
    """
    yr_f = years.astype(np.float64)
    yr_tr = yr_f[tr_mask]
    y_tr = y_raw[tr_mask].astype(np.float64)

    if regime == "frozen":
        y_anom = y_raw - float(np.mean(y_tr))
        X_out = X_raw.copy()
    elif regime == "detrended_y":
        sy, iy = np.polyfit(yr_tr, y_tr, 1)
        y_anom = y_raw - (sy * yr_f + iy)
        X_out = X_raw.copy()
    elif regime == "detrended_xy":
        sy, iy = np.polyfit(yr_tr, y_tr, 1)
        y_anom = y_raw - (sy * yr_f + iy)
        X_out = np.empty_like(X_raw, dtype=np.float64)
        for j in range(X_raw.shape[1]):
            sx, ix = np.polyfit(yr_tr, X_raw[tr_mask, j], 1)
            X_out[:, j] = X_raw[:, j] - (sx * yr_f + ix)
    else:
        raise ValueError(f"Unknown regime {regime}")

    q1, q2 = np.percentile(y_anom[tr_mask], [100.0 / 3.0, 200.0 / 3.0])
    labels = np.ones(len(y_anom), dtype=np.int64)
    labels[y_anom < q1] = 0
    labels[y_anom > q2] = 2
    return X_out, y_anom, labels, (float(q1), float(q2))


def evaluate_blocked_cv_v2(
    years: np.ndarray,
    X: np.ndarray,
    y_raw: np.ndarray,
    *,
    regime: str = "detrended_xy",
    model_kind: str = "ordinal",  # 'ordinal' | 'emos' | 'multinomial'
    n_folds: int = 5,
    purge_years: int = 1,
    block_len: int = 2,
    n_boot: int = 5000,
    include_rev: bool = True,
    non_negative_emos: bool = True,
    M_arr: np.ndarray | None = None,
    S2_arr: np.ndarray | None = None,
) -> dict[str, Any]:
    """5-fold 1-year-purged blocked CV with exact (1/3,1/3,1/3) reference invariance (C5)."""
    n = len(years)
    fold_bounds = np.array_split(np.arange(n), n_folds)
    oof_y = np.zeros(n, dtype=np.int64)
    oof_p = np.zeros((n, 3), dtype=np.float64)
    oof_ref = np.full((n, 3), 1.0 / 3.0, dtype=np.float64)

    for te_idx in fold_bounds:
        te_mask = np.zeros(n, dtype=bool)
        te_mask[te_idx] = True
        te_y_min, te_y_max = int(years[te_idx[0]]), int(years[te_idx[-1]])
        tr_mask = (years < te_y_min - purge_years) | (years > te_y_max + purge_years)

        X_adj, y_anom, y_lab, _ = make_fold_labels_and_X(years, X, y_raw, tr_mask, regime=regime)

        if model_kind == "ordinal":
            proba = fit_predict_ordinal_logistic(years[tr_mask], X_adj[tr_mask], y_lab[tr_mask], X_adj[te_mask], purge_years=purge_years)
        elif model_kind == "emos":
            proba = fit_predict_nq_emos(
                years[tr_mask], X_adj[tr_mask, 0], y_anom[tr_mask], X_adj[te_mask, 0],
                non_negative=non_negative_emos, purge_years=purge_years,
                M_tr=M_arr[tr_mask] if M_arr is not None else None,
                M_te=M_arr[te_mask] if M_arr is not None else None,
                S2_tr=S2_arr[tr_mask] if S2_arr is not None else None,
                S2_te=S2_arr[te_mask] if S2_arr is not None else None,
            )
        elif model_kind == "multinomial":
            proba = fit_predict_multinomial_legacy(years[tr_mask], X_adj[tr_mask], y_lab[tr_mask], X_adj[te_mask], purge_years=purge_years)
        else:
            raise ValueError(model_kind)

        oof_y[te_mask] = y_lab[te_mask]
        oof_p[te_mask] = proba

    res = bootstrap_skill_ci(years, oof_y, oof_p, oof_ref, block_len=block_len, n_boot=n_boot, include_rev=include_rev)
    res["oof_years"] = years.tolist()
    res["oof_y"] = oof_y.tolist()
    res["oof_proba"] = np.round(oof_p, 5).tolist()
    res["oof_ref"] = np.round(oof_ref, 5).tolist()
    return res


def evaluate_causal_expanding_cv(
    years: np.ndarray,
    X: np.ndarray,
    y_raw: np.ndarray,
    *,
    start_test_year: int = 1998,
    regime: str = "frozen",  # 'frozen' | 'detrended_xy'
    model_kind: str = "ordinal",
    purge_years: int = 1,
    block_len: int = 2,
    n_boot: int = 5000,
    include_rev: bool = False,
) -> dict[str, Any]:
    """Strictly causal expanding-window CV: for test year t >= start_test_year, train ONLY on years <= t - 1 - purge_years (C2)."""
    te_yrs, te_y, te_p = [], [], []
    for i, ty in enumerate(years):
        if ty < start_test_year:
            continue
        tr_mask = years <= (ty - 1 - purge_years)
        if int(np.sum(tr_mask)) < 12:
            continue
        X_adj, y_anom, y_lab, _ = make_fold_labels_and_X(years, X, y_raw, tr_mask, regime=regime)
        if model_kind == "ordinal":
            p_i = fit_predict_ordinal_logistic(years[tr_mask], X_adj[tr_mask], y_lab[tr_mask], X_adj[i : i + 1], purge_years=purge_years)[0]
        elif model_kind == "emos":
            p_i = fit_predict_nq_emos(years[tr_mask], X_adj[tr_mask, 0], y_anom[tr_mask], X_adj[i : i + 1, 0], non_negative=False, purge_years=purge_years)[0]
        else:
            p_i = fit_predict_multinomial_legacy(years[tr_mask], X_adj[tr_mask], y_lab[tr_mask], X_adj[i : i + 1], purge_years=purge_years)[0]
        te_yrs.append(int(ty))
        te_y.append(int(y_lab[i]))
        te_p.append(p_i)

    ya_yrs = np.asarray(te_yrs, dtype=np.int64)
    ya = np.asarray(te_y, dtype=np.int64)
    pa = np.asarray(te_p, dtype=np.float64)
    ra = np.full((len(ya), 3), 1.0 / 3.0, dtype=np.float64)
    res = bootstrap_skill_ci(ya_yrs, ya, pa, ra, block_len=block_len, n_boot=n_boot, include_rev=include_rev)
    res["test_class_counts"] = np.bincount(ya, minlength=3).tolist()
    res["mean_issued_proba"] = [round(float(x), 4) for x in np.mean(pa, axis=0)]
    res["oof_years"] = te_yrs
    res["oof_y"] = ya.tolist()
    res["oof_proba"] = np.round(pa, 5).tolist()
    res["oof_ref"] = np.round(ra, 5).tolist()
    return res


def evaluate_prospective_normal_regime(
    years: np.ndarray,
    X: np.ndarray,
    y_raw: np.ndarray,
    *,
    normal_mode: str,   # 'frozen' | 'rolling' | 'static_detrend' | 'expanding_linear'
    model_mode: str,    # 'frozen' | 'rolling' | 'expanding'
    model_kind: str = "ordinal",  # 'ordinal' | 'emos' | 'multinomial'
    window_years: int = 25,
    train_end: int = 2007,
    test_start: int = 2009,
    test_end: int = 2023,
    purge_years: int = 1,
    block_len: int = 2,
    n_boot: int = 5000,
) -> dict[str, Any]:
    """Unified prospective 2009-2023 evaluator supporting 2x2 factorial ablations,
    W in {10..30} rolling windows, and causal annually updated expanding linear-trend normals (C1, C2).
    """
    yr_f = years.astype(np.float64)
    te_yrs, te_y, te_p = [], [], []

    for i, ty in enumerate(years):
        if ty < test_start or ty > test_end:
            continue

        # 1. Select normal-defining mask (strictly causal with purge_years!)
        if normal_mode in ("frozen", "static_detrend"):
            n_mask = years <= train_end
        elif normal_mode == "rolling":
            # [t - W - purge, t - 1 - purge]
            n_mask = (years >= ty - window_years - purge_years) & (years <= ty - 1 - purge_years)
        elif normal_mode == "expanding_linear":
            n_mask = years <= (ty - 1 - purge_years)
        else:
            raise ValueError(normal_mode)

        # 2. Select model-training mask
        if model_mode == "frozen":
            m_mask = years <= train_end
        elif model_mode == "rolling":
            m_mask = (years >= ty - window_years - purge_years) & (years <= ty - 1 - purge_years)
        elif model_mode == "expanding":
            m_mask = years <= (ty - 1 - purge_years)
        else:
            raise ValueError(model_mode)

        if int(np.sum(n_mask)) < 8 or int(np.sum(m_mask)) < 8:
            continue

        # 3. Compute y anomalies & tercile edges strictly from n_mask
        if normal_mode in ("static_detrend", "expanding_linear"):
            sy, iy = np.polyfit(yr_f[n_mask], y_raw[n_mask], 1)
            y_anom = y_raw - (sy * yr_f + iy)
            # Also symmetrically detrend X if expanding_linear/static_detrend on m_mask
            X_adj = np.empty_like(X, dtype=np.float64)
            for j in range(X.shape[1]):
                sx, ix = np.polyfit(yr_f[m_mask], X[m_mask, j], 1)
                X_adj[:, j] = X[:, j] - (sx * yr_f + ix)
        else:
            y_anom = y_raw - float(np.mean(y_raw[n_mask]))
            X_adj = X.copy()

        q1, q2 = np.percentile(y_anom[n_mask], [100.0 / 3.0, 200.0 / 3.0])
        y_lab = np.ones(len(y_raw), dtype=np.int64)
        y_lab[y_anom < q1] = 0
        y_lab[y_anom > q2] = 2

        if len(np.unique(y_lab[m_mask])) < 3:
            continue

        if model_kind == "ordinal":
            p_i = fit_predict_ordinal_logistic(years[m_mask], X_adj[m_mask], y_lab[m_mask], X_adj[i : i + 1], purge_years=purge_years)[0]
        elif model_kind == "emos":
            p_i = fit_predict_nq_emos(years[m_mask], X_adj[m_mask, 0], y_anom[m_mask], X_adj[i : i + 1, 0], non_negative=False, purge_years=purge_years)[0]
        elif model_kind == "multinomial":
            p_i = fit_predict_multinomial_legacy(years[m_mask], X_adj[m_mask], y_lab[m_mask], X_adj[i : i + 1], purge_years=purge_years)[0]
        else:
            raise ValueError(model_kind)

        te_yrs.append(int(ty))
        te_y.append(int(y_lab[i]))
        te_p.append(p_i)

    ya_yrs = np.asarray(te_yrs, dtype=np.int64)
    ya = np.asarray(te_y, dtype=np.int64)
    pa = np.asarray(te_p, dtype=np.float64)
    ra = np.full((len(ya), 3), 1.0 / 3.0, dtype=np.float64)
    res = bootstrap_skill_ci(ya_yrs, ya, pa, ra, block_len=block_len, n_boot=n_boot, include_rev=False)
    res["test_class_counts"] = np.bincount(ya, minlength=3).tolist()
    res["mean_issued_proba"] = [round(float(x), 4) for x in np.mean(pa, axis=0)]
    res["pred_class_counts"] = np.bincount(np.argmax(pa, axis=1), minlength=3).tolist()
    return res


# ===========================================================================
# 5. C3 Boundary-Leakage Audit & Exact vs 7-Day Diagnostics
# ===========================================================================

def run_c3_boundary_audit(
    era5_exact: dict[str, dict[tuple[int, int], float]],
    era5_hydro: dict[str, dict[tuple[int, int], float]],
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    # 1. 35-day Februaries & DJF week counts
    feb_5wk = [yr for yr in range(1983, 2025) if era5_hydro["n_weeks"].get((yr, 2), 4) == 5]
    djf_12wk = [
        yr for yr in range(1983, 2025)
        if sum(era5_hydro["n_weeks"].get((yr + dy, mm), 0) for dy, mm in SEASON_MONTHS["DJF"]) == 12
    ]
    out["feb_35day_years"] = feb_5wk
    out["djf_12wk_count"] = len(djf_12wk)

    # 2. Cross-boundary spillover r(hydro_tp[m] - exact_tp[m], exact_tp[m-1]) in 5-wk vs 4-wk Dec & Jun
    spill: dict[str, Any] = {}
    for m_name, mo, prev_mo in [("Dec", 12, 11), ("Jun", 6, 5)]:
        for nw_label, nw_val in [("5wk", 5), ("4wk", 4)]:
            diffs, prevs, ro_curr, ro_prev = [], [], [], []
            for yr in range(1983, 2025):
                if era5_hydro["n_weeks"].get((yr, mo)) != nw_val:
                    continue
                if (yr, mo) in era5_hydro["tp_mm_day"] and (yr, mo) in era5_exact["tp_mm_day"] and (yr, prev_mo) in era5_exact["tp_mm_day"]:
                    diffs.append(era5_hydro["tp_mm_day"][(yr, mo)] - era5_exact["tp_mm_day"][(yr, mo)])
                    prevs.append(era5_exact["tp_mm_day"][(yr, prev_mo)])
                if (yr, mo) in era5_hydro["ro_tot_mm_day"] and (yr, prev_mo) in era5_hydro["ro_tot_mm_day"]:
                    ro_curr.append(era5_hydro["ro_tot_mm_day"][(yr, mo)])
                    ro_prev.append(era5_hydro["ro_tot_mm_day"][(yr, prev_mo)])
            spill[f"{m_name}_{nw_label}"] = {
                "n": len(diffs),
                "spillover_r_tp": round(float(np.corrcoef(diffs, prevs)[0, 1]), 4) if len(diffs) > 3 else None,
                "boundary_runoff_pers_r": round(float(np.corrcoef(ro_prev, ro_curr)[0, 1]), 4) if len(ro_curr) > 3 else None,
            }
    out["boundary_spillover"] = spill

    # 3. Seasonal precipitation tercile flips (1983-2024, N=42)
    flips = {}
    for seas in SEASONS:
        sh = compute_seasonal_map(era5_hydro["tp_mm_day"], seas, 1983, 2024)
        se = compute_seasonal_map(era5_exact["tp_mm_day"], seas, 1983, 2024)
        yrs = sorted(set(sh) & set(se))
        vh = np.array([sh[y] for y in yrs])
        ve = np.array([se[y] for y in yrs])
        qh = np.percentile(vh, [100 / 3, 200 / 3])
        qe = np.percentile(ve, [100 / 3, 200 / 3])
        lh = np.where(vh < qh[0], 0, np.where(vh > qh[1], 2, 1))
        le = np.where(ve < qe[0], 0, np.where(ve > qe[1], 2, 1))
        flips[seas] = {
            "n": len(yrs),
            "r": round(float(np.corrcoef(vh, ve)[0, 1]), 4),
            "n_flips": int(np.sum(lh != le)),
            "pct_flips": round(100.0 * float(np.mean(lh != le)), 1),
        }
    out["precip_tercile_flips"] = flips

    # 4. Monthly T2m offset (era5_hydro - era5_exact, 1981-2024)
    t2m_off = {}
    for mo in range(1, 13):
        ds = [
            era5_hydro["t2m_C"][(yr, mo)] - era5_exact["t2m_C"][(yr, mo)]
            for yr in range(1981, 2025)
            if (yr, mo) in era5_hydro["t2m_C"] and (yr, mo) in era5_exact["t2m_C"]
        ]
        t2m_off[f"M{mo:02d}"] = round(float(np.mean(ds)), 3)
    out["t2m_offset_hydro_minus_exact_C"] = t2m_off
    return out


# ===========================================================================
# 6. C6 / C7 / C8 Finite-Ensemble Fair Scoring, Partial-r & ANOVA RPC/SNR Utilities
# ===========================================================================

def equal_year_weighted_quantiles(mem_rows: list[np.ndarray], qs: list[float]) -> tuple[float, ...]:
    """Compute quantiles giving every training year equal weight 1/n_tr regardless of M_i (C6)."""
    vals, weights = [], []
    n_y = len(mem_rows)
    for mv in mem_rows:
        m = len(mv)
        vals.append(mv)
        weights.append(np.full(m, 1.0 / (n_y * m), dtype=np.float64))
    v = np.concatenate(vals)
    w = np.concatenate(weights)
    order = np.argsort(v)
    v, w = v[order], w[order]
    cdf = np.cumsum(w) - 0.5 * w
    return tuple(float(np.interp(q, cdf, v)) for q in qs)


def fair_and_debiased_rpss_ci(
    years: np.ndarray,
    y_true: np.ndarray,
    counts_mat: np.ndarray,  # (N, 3) raw member counts per tercile
    M_arr: np.ndarray,       # (N,) ensemble size per year
    *,
    block_len: int = 2,
    n_boot: int = 5000,
    seed: int = 2031,
) -> dict[str, Any]:
    """Compute standard smoothed empirical RPSS, Weigel et al. (2007) debiased RPSS_D,
    and Ferro (2014) Fair RPSS (fRPSS) with gap-respecting block-bootstrap CIs (C6).
    """
    n = len(y_true)
    oh = np.zeros((n, 3), dtype=np.float64)
    oh[np.arange(n), y_true] = 1.0
    cdf_o = np.cumsum(oh, axis=1)[:, :-1]

    # Raw member probabilities
    p_raw = counts_mat / M_arr[:, None]
    cdf_p = np.cumsum(p_raw, axis=1)[:, :-1]
    rps_raw = np.sum((cdf_p - cdf_o) ** 2, axis=1)

    # Exact climatological reference (1/3, 1/3, 1/3)
    p_ref = np.full((n, 3), 1.0 / 3.0, dtype=np.float64)
    rps_ref = rps_score(y_true, p_ref)

    # Weigel et al. (2007) Eq. (12) finite-ensemble debiasing D_i = (K^2 - 1)/(6 K M_i) = 4 / (9 M_i) for K=3
    D_i = 4.0 / (9.0 * M_arr)
    rps_ref_D = rps_ref + D_i

    # Ferro (2014) Fair RPS: subtract F_m(1 - F_m)/(M_i - 1) at each cumulative threshold m=1..K-1
    fair_corr = np.sum(cdf_p * (1.0 - cdf_p) / np.maximum(M_arr[:, None] - 1.0, 1.0), axis=1)
    frps = rps_raw - fair_corr

    # Laplace-smoothed empirical RPSS (for comparison)
    p_lap = (counts_mat + 0.5) / (M_arr[:, None] + 1.5)
    rps_lap = rps_score(y_true, p_lap)

    rng = np.random.default_rng(seed)
    idx = gap_respecting_block_indices(years, block_len, n_boot, rng)

    def _boot(lf: np.ndarray, lr: np.ndarray) -> dict[str, Any]:
        pt = 1.0 - float(np.mean(lf)) / float(np.mean(lr))
        ss = 1.0 - np.mean(lf[idx], axis=1) / np.mean(lr[idx], axis=1)
        lo, hi = np.percentile(ss, [2.5, 97.5])
        return {
            "point": round(pt, 4),
            "ci_lo": round(float(lo), 4),
            "ci_hi": round(float(hi), 4),
            "sig_pos_95": bool(lo > 0.0),
        }

    return {
        "laplace_rpss": _boot(rps_lap, rps_ref),
        "raw_rpss": _boot(rps_raw, rps_ref),
        "weigel_rpss_D": _boot(rps_raw, rps_ref_D),
        "ferro_fair_rpss": _boot(frps, rps_ref),
    }


def partial_corr_ci(
    years: np.ndarray,
    x: np.ndarray,
    y: np.ndarray,
    z: np.ndarray,
    *,
    block_len: int = 2,
    n_boot: int = 5000,
    seed: int = 2033,
) -> dict[str, Any]:
    """Partial correlation r(x, y | z) with gap-respecting block-bootstrap 95% CI (C8)."""
    m = np.isfinite(x) & np.isfinite(y) & np.isfinite(z)
    yrs, xv, yv, zv = years[m], x[m], y[m], z[m]
    n = len(yrs)
    if n < 6:
        return {"n": int(n), "r": float("nan"), "ci_lo": float("nan"), "ci_hi": float("nan")}

    def _pcorr(xa: np.ndarray, ya: np.ndarray, za: np.ndarray) -> float:
        zc = za - np.mean(za)
        denom = float(np.dot(zc, zc))
        if denom < 1e-12:
            return float(np.corrcoef(xa, ya)[0, 1])
        rx = (xa - np.mean(xa)) - (float(np.dot(xa - np.mean(xa), zc)) / denom) * zc
        ry = (ya - np.mean(ya)) - (float(np.dot(ya - np.mean(ya), zc)) / denom) * zc
        d = math.sqrt(float(np.dot(rx, rx) * np.dot(ry, ry)))
        return float(np.dot(rx, ry) / d) if d > 1e-12 else float("nan")

    r0 = _pcorr(xv, yv, zv)
    rng = np.random.default_rng(seed)
    idx = gap_respecting_block_indices(yrs, block_len, n_boot, rng)
    rb = np.array([_pcorr(xv[row], yv[row], zv[row]) for row in idx], dtype=np.float64)
    rb = rb[np.isfinite(rb)]
    lo, hi = np.percentile(rb, [2.5, 97.5])
    p_two = float(min(1.0, 2.0 * min(np.mean(rb <= 0.0), np.mean(rb >= 0.0))))
    return {"n": int(n), "r": round(r0, 4), "ci_lo": round(float(lo), 4), "ci_hi": round(float(hi), 4), "p_two_sided": round(p_two, 4)}


def anova_rpc_and_snr(mem_rows: list[np.ndarray], obs_a: np.ndarray) -> dict[str, Any]:
    """Unbiased ANOVA signal variance, total variance, SNR, and Scaife & Smith (2018) RPC (C8)."""
    # One-way random-effects ANOVA for unbalanced M_i
    K = len(mem_rows)
    ms = np.array([len(m) for m in mem_rows], dtype=np.float64)
    N_tot = float(np.sum(ms))
    means = np.array([float(np.mean(m)) for m in mem_rows], dtype=np.float64)
    grand = float(np.sum(ms * means) / N_tot)
    ss_between = float(np.sum(ms * (means - grand) ** 2))
    ss_within = float(sum(np.sum((m - float(np.mean(m))) ** 2) for m in mem_rows))
    ms_between = ss_between / max(K - 1, 1)
    ms_within = ss_within / max(N_tot - K, 1.0)
    m0 = (N_tot - float(np.sum(ms ** 2)) / N_tot) / max(K - 1, 1)
    var_sig = max(0.0, (ms_between - ms_within) / max(m0, 1e-12))
    var_noise = ms_within
    var_tot = var_sig + var_noise
    pc_mod = math.sqrt(var_sig / var_tot) if var_tot > 1e-12 else 0.0
    r_obs = float(np.corrcoef(means, obs_a)[0, 1]) if len(obs_a) == K else float("nan")
    rpc = (r_obs / pc_mod) if pc_mod > 1e-6 else float("nan")
    return {
        "var_signal": round(var_sig, 5),
        "var_noise": round(var_noise, 5),
        "snr_ratio": round(var_sig / max(var_noise, 1e-12), 4),
        "pc_mod": round(pc_mod, 4),
        "r_ensmean_obs": round(r_obs, 4),
        "rpc": round(rpc, 3) if np.isfinite(rpc) else None,
    }


def build_additional_usgs_composites(usgs_cols: dict[str, dict[tuple[int, int], float]]) -> dict[str, dict[tuple[int, int], float]]:
    """Add 6-gauge HCDN-2009 core (538-540/540 mo) composites cleanly in-memory."""
    hcdn6_ids = ["03528000", "03497300", "03531500", "03540500", "03574500", "03604000"]
    tot_a6 = sum(AREA_BY_ID[i] for i in hcdn6_ids)
    out = dict(usgs_cols)
    aw6, eq6, avail6 = {}, {}, {}
    for yr in range(1980, 2025):
        for mo in range(1, 13):
            key = (yr, mo)
            av = [i for i in hcdn6_ids if key in usgs_cols[f"r_{i}_mm_day"]]
            if len(av) == len(hcdn6_ids):
                aw6[key] = sum(usgs_cols[f"r_{i}_mm_day"][key] * AREA_BY_ID[i] for i in av) / tot_a6
                eq6[key] = sum(usgs_cols[f"r_{i}_mm_day"][key] for i in av) / len(av)
            if av:
                ta = sum(AREA_BY_ID[i] for i in av)
                avail6[key] = sum(usgs_cols[f"r_{i}_mm_day"][key] * AREA_BY_ID[i] for i in av) / ta
    out["r_hcdn6_aw_mm_day"] = aw6
    out["r_hcdn6_eq_mm_day"] = eq6
    out["r_hcdn6_avail_aw_mm_day"] = avail6
    return out
