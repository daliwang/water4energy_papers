#!/usr/bin/env python3
"""
v2 Mac-Revision Comprehensive Probabilistic Verification Engine for *Climate Services*.

Non-destructive v2 pipeline addressing all Mac-executable Co-Scientist Pass 1 critiques
(C1 through C9) without altering any v1 scripts, results, figures, or manuscript files.

Outputs (written to ../results_v2/):
  - v2_verification_summary.json  (Atmospheric, ERA5 runoff, C3 boundary audit, C1 NAO 2x2
                                   & W=10..30/linear normals, CFSv2 diagnostics, E3SMv3
                                   M_i/spread-aware EMOS + Weigel/Ferro fair RPSS + partial-r
                                   + Gulf SST + matched head-to-head + BH-FDR q-values)
  - v2_usgs_validation.json       (8-gauge expanded USGS network, non-stationarity drift audit,
                                   4 regimes [frozen, sym-detrended XY, causal expanding,
                                   prospective 2009-2023], ONI+lagged Q & sw23/sw4 ablations,
                                   area-weighted vs equal-weight & East vs Central-West splits,
                                   DJF 1997 N=40/42 check, 3-cat reservoir utility, Q20/Q80
                                   extremes, compound JJA low-Q + high-T, BH-FDR q-values)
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
OUT_DIR = PAPER_ROOT / "results_v2"

ERA5_EXACT_CSV = STAGED_DIR / "tva_monthly_means_1980_2024.csv"
ERA5_HYDRO_CSV = STAGED_DIR / "era5_tva_monthly_hydro_1980_2025.csv"
DAYMET_CSV = STAGED_DIR / "tva_monthly_means_daymet_1980_2024.csv"
USGS_EXPANDED_CSV = STAGED_DIR / "usgs_tva_expanded_monthly_1980_2024.csv"
CFSV2_CSV = STAGED_DIR / "cfsv2_oct_tva_1982_2022.csv"
E3SM_CSV = STAGED_DIR / "e3sm_s2s2d_tva_monthly_10mem.csv"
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

    When M_tr and S2_tr are provided (E3SMv3 heterogeneous 3 vs 6-10 member eras):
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
# 6. C6 / C7 / C8 E3SMv3 S2S2D Upgraded Evaluation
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


def evaluate_e3sm_v2(
    e3sm_csv: Path,
    era5_exact: dict[str, dict[tuple[int, int], float]],
    era5_hydro: dict[str, dict[tuple[int, int], float]],
    usgs_cols: dict[str, dict[tuple[int, int], float]],
    oni_map: dict[tuple[int, str], float],
    cfsv2_djf: dict[int, float],
    *,
    n_boot: int = 5000,
) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    with e3sm_csv.open("r", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r.get("status", "ok") == "ok":
                rows.append(r)

    by_im: dict[tuple[int, int, str, int], dict[str, Any]] = {}
    cases_by_im: dict[int, set[int]] = defaultdict(set)
    for r in rows:
        im, iy, lm = int(r["init_month"]), int(r["init_year"]), int(r["lead_month"])
        by_im[(im, iy, r["member"], lm)] = r
        cases_by_im[im].add(iy)

    all_mems = [f"EN{k:02d}" for k in range(10)]

    def _collect_members(im: int, lmonths: tuple[int, ...], col: str, min_m: int = 3) -> dict[int, np.ndarray]:
        by_iy: dict[int, list[float]] = defaultdict(list)
        for iy in sorted(cases_by_im[im]):
            for mem in all_mems:
                vals = []
                for lm in lmonths:
                    rec = by_im.get((im, iy, mem, lm))
                    if rec is None or rec.get(col, "") == "":
                        break
                    fv = float(rec[col])
                    if not np.isfinite(fv):
                        break
                    vals.append(fv)
                if len(vals) == len(lmonths):
                    by_iy[iy].append(float(np.mean(vals)))
        return {iy: np.asarray(vs, dtype=np.float64) for iy, vs in by_iy.items() if len(vs) >= min_m}

    # Document exact M_i exceptions and missing years (C6)
    m_inventory: dict[str, Any] = {}
    for im, name in [(5, "May"), (11, "Nov")]:
        per_yr = {}
        missing_yrs = []
        exceptions = {}
        for iy in range(1980, 2019):
            m_tp = len(_collect_members(im, (2, 3, 4), "tp_mm_day", min_m=1).get(iy, []))
            m_qd = len(_collect_members(im, (2, 3, 4), "qdrai_mm_day", min_m=1).get(iy, []))
            per_yr[str(iy)] = {"M_tp_L1": m_tp, "M_qdrai_L1": m_qd}
            if m_tp == 0:
                missing_yrs.append(iy)
            elif (iy <= 1996 and m_tp != 3) or (iy >= 1998 and m_tp < 6) or (m_tp < 3) or (m_qd != m_tp):
                exceptions[str(iy)] = {"M_tp_L1": m_tp, "M_qdrai_L1": m_qd}
        m_inventory[name] = {"missing_init_years": missing_yrs, "m_exceptions": exceptions}

    target_specs = [
        (11, "DJF", 1, (2, 3, 4), 1),
        (11, "MAM", 2, (5, 6, 7), 1),
        (11, "JJA", 3, (8, 9, 10), 1),
        (11, "SON", 4, (11, 12, 13), 1),
        (11, "DJF_Y2", 5, (14, 15, 16), 2),
        (5, "JJA", 1, (2, 3, 4), 0),
        (5, "SON", 2, (5, 6, 7), 0),
        (5, "DJF", 3, (8, 9, 10), 1),
        (5, "MAM", 4, (11, 12, 13), 1),
        (5, "JJA_Y2", 5, (14, 15, 16), 1),
    ]
    var_pairs = [
        ("tp_mm_day", "precip", era5_exact["tp_mm_day"]),
        ("t2m_C", "temp", era5_exact["t2m_C"]),
        ("qrunoff_mm_day", "ro_tot", era5_hydro["ro_tot_mm_day"]),
        ("qdrai_mm_day", "ssro", era5_hydro["ssro_mm_day"]),
        ("qover_mm_day", "sro", era5_hydro["sro_mm_day"]),
    ]

    out: dict[str, Any] = {
        "member_inventory": m_inventory,
        "direct_dynamical": {},
        "era_stratified_and_3mem_subsampling": {},
        "enso_skill": {},
        "teleconnection_attribution_c8": {},
        "matched_head_to_head_c7": {},
    }

    # --- 6A. Direct Dynamical Verification with Uniform Detrending, M_i/Spread-Aware EMOS,
    #         Equal-Year-Weighted Empirical Quantiles, Weigel RPSS_D, Ferro Fair RPSS, & BH-FDR ---
    det_keys_for_fdr = []
    det_corr_p2, det_emos_p1, det_emos_p2 = [], [], []

    for im, label, lead_seas, lmonths, yoff in target_specs:
        base_seas = label.replace("_Y2", "")
        for e3sm_col, short_var, obs_monthly in var_pairs:
            obs_seas = compute_seasonal_map(obs_monthly, base_seas, 1980, 2025)
            mem_by_iy = _collect_members(im, lmonths, e3sm_col, min_m=3)

            valid_years, mem_rows, ens_means, ens_s2, ens_m, obs_rows = [], [], [], [], [], []
            for iy in sorted(mem_by_iy):
                ty = iy + yoff
                if ty in obs_seas:
                    mv = mem_by_iy[iy]
                    valid_years.append(ty)
                    mem_rows.append(mv)
                    ens_means.append(float(np.mean(mv)))
                    ens_s2.append(float(np.var(mv, ddof=1)))
                    ens_m.append(len(mv))
                    obs_rows.append(obs_seas[ty])
            if len(valid_years) < 15:
                continue

            yrs_a = np.asarray(valid_years, dtype=np.int64)
            obs_a = np.asarray(obs_rows, dtype=np.float64)
            em_a = np.asarray(ens_means, dtype=np.float64)
            s2_a = np.asarray(ens_s2, dtype=np.float64)
            m_a = np.asarray(ens_m, dtype=np.float64)

            for regime in ("frozen", "detrended_y"):
                # Uniform policy: target y is frozen or fold-detrended; dynamical ensemble mean X is
                # NOT extrapolated via noisy fold-linear trend (consistent across ERA5, USGS, CFSv2! C6 fix).
                n = len(yrs_a)
                folds = np.array_split(np.arange(n), 5)
                oof_y = np.zeros(n, dtype=np.int64)
                oof_counts = np.zeros((n, 3), dtype=np.float64)
                oof_p_emos_homo = np.zeros((n, 3), dtype=np.float64)
                oof_p_emos_hetero = np.zeros((n, 3), dtype=np.float64)
                oof_ref = np.full((n, 3), 1.0 / 3.0, dtype=np.float64)

                for te_idx in folds:
                    te_mask = np.zeros(n, dtype=bool)
                    te_mask[te_idx] = True
                    tr_mask = (yrs_a < yrs_a[te_idx[0]] - 1) | (yrs_a > yrs_a[te_idx[-1]] + 1)

                    _, y_anom, y_lab, _ = make_fold_labels_and_X(yrs_a, em_a[:, None], obs_a, tr_mask, regime=regime)
                    tr_mrows = [mem_rows[i] for i in np.where(tr_mask)[0]]
                    mq1, mq2 = equal_year_weighted_quantiles(tr_mrows, [1.0 / 3.0, 2.0 / 3.0])

                    for i in te_idx:
                        mv = mem_rows[i]
                        c0 = float(np.sum(mv < mq1))
                        c2 = float(np.sum(mv > mq2))
                        c1 = float(len(mv) - c0 - c2)
                        oof_counts[i] = [c0, c1, c2]
                        oof_y[i] = y_lab[i]

                    oof_p_emos_homo[te_mask] = fit_predict_nq_emos(
                        yrs_a[tr_mask], em_a[tr_mask], y_anom[tr_mask], em_a[te_mask],
                        non_negative=True, lam_grid=(3.0,), purge_years=1,
                    )
                    oof_p_emos_hetero[te_mask] = fit_predict_nq_emos(
                        yrs_a[tr_mask], em_a[tr_mask], y_anom[tr_mask], em_a[te_mask],
                        non_negative=True, lam_grid=(1.0, 3.0, 10.0, 30.0), purge_years=1,
                        M_tr=m_a[tr_mask], M_te=m_a[te_mask], S2_tr=s2_a[tr_mask], S2_te=s2_a[te_mask],
                    )

                if regime == "detrended_y":
                    so, io = np.polyfit(yrs_a.astype(float), obs_a, 1)
                    se, ie = np.polyfit(yrs_a.astype(float), em_a, 1)
                    corr_info = bootstrap_corr_ci(yrs_a, em_a - (se * yrs_a + ie), obs_a - (so * yrs_a + io), n_boot=n_boot)
                else:
                    corr_info = bootstrap_corr_ci(yrs_a, em_a, obs_a, n_boot=n_boot)

                emp_info = fair_and_debiased_rpss_ci(yrs_a, oof_y, oof_counts, m_a, n_boot=n_boot)
                homo_info = bootstrap_skill_ci(yrs_a, oof_y, oof_p_emos_homo, oof_ref, n_boot=n_boot, include_rev=(lead_seas in (1, 3)))
                hetero_info = bootstrap_skill_ci(yrs_a, oof_y, oof_p_emos_hetero, oof_ref, n_boot=n_boot, include_rev=(lead_seas in (1, 3)))

                # Era sharpness diagnostic (M=3 <=1997 vs M>=6 >=1999) for key DJF cases
                era_diag = {}
                if label == "DJF" and short_var in ("precip", "ro_tot"):
                    for elbl, emask in [("M3_le1997", m_a == 3), ("Mge6_ge1998", m_a >= 6)]:
                        if int(np.sum(emask)) >= 6:
                            sh_h = float(np.mean(np.max(np.abs(oof_p_emos_homo[emask] - 1.0 / 3.0), axis=1)))
                            sh_m = float(np.mean(np.max(np.abs(oof_p_emos_hetero[emask] - 1.0 / 3.0), axis=1)))
                            rpss_h = 1.0 - float(np.mean(rps_score(oof_y[emask], oof_p_emos_homo[emask]))) / float(np.mean(rps_score(oof_y[emask], oof_ref[emask])))
                            rpss_m = 1.0 - float(np.mean(rps_score(oof_y[emask], oof_p_emos_hetero[emask]))) / float(np.mean(rps_score(oof_y[emask], oof_ref[emask])))
                            era_diag[elbl] = {
                                "n": int(np.sum(emask)),
                                "ensmean_sd": round(float(np.std(em_a[emask])), 4),
                                "homo_sharpness": round(sh_h, 4),
                                "homo_rpss": round(rpss_h, 4),
                                "hetero_sharpness": round(sh_m, 4),
                                "hetero_rpss": round(rpss_m, 4),
                            }

                key = f"init{im:02d}_{label}_L{lead_seas}_{short_var}_{regime}"
                out["direct_dynamical"][key] = {
                    "n_years": int(n),
                    "year_range": [int(yrs_a[0]), int(yrs_a[-1])],
                    "mean_members": round(float(np.mean(m_a)), 2),
                    "ensmean_corr": corr_info,
                    "empirical_eq_year": emp_info,
                    "emos_homo": homo_info,
                    "emos_hetero": hetero_info,
                    "anova_rpc": anova_rpc_and_snr(mem_rows, obs_a),
                    "era_sharpness_diag": era_diag,
                }
                if regime == "detrended_y":
                    det_keys_for_fdr.append(key)
                    det_corr_p2.append(corr_info["p_two_sided"])
                    det_emos_p1.append(hetero_info["rpss"]["p_one_sided"])
                    det_emos_p2.append(hetero_info["rpss"]["p_two_sided"])

    # Attach BH-FDR q-values across all 50 E3SM direct dynamical cells
    q_corr = bh_fdr(det_corr_p2)
    q_e1 = bh_fdr(det_emos_p1)
    q_e2 = bh_fdr(det_emos_p2)
    for k, qc, q1, q2 in zip(det_keys_for_fdr, q_corr, q_e1, q_e2):
        out["direct_dynamical"][k]["bh_fdr_m50"] = {"corr_q_two": qc, "emos_q_one": q1, "emos_q_two": q2}

    # --- 6B. Era-Stratified & 2,000-Draw Fixed-3-Member Monte Carlo Subsampling on 1998-2018 (C6) ---
    rng_mc = np.random.default_rng(202606)
    for tag, im, lmonths, yoff, col, obs_map in [
        ("Nov_DJF_L1_precip", 11, (2, 3, 4), 1, "tp_mm_day", compute_seasonal_map(era5_exact["tp_mm_day"], "DJF", 1980, 2024)),
        ("Nov_DJF_L1_ro_tot", 11, (2, 3, 4), 1, "qrunoff_mm_day", compute_seasonal_map(era5_hydro["ro_tot_mm_day"], "DJF", 1980, 2024)),
        ("Nov_DJF_L1_usgs_hcdn6", 11, (2, 3, 4), 1, "qrunoff_mm_day", compute_seasonal_map(usgs_cols["r_hcdn6_aw_mm_day"], "DJF", 1980, 2024)),
        ("May_DJF_L3_precip", 5, (8, 9, 10), 1, "tp_mm_day", compute_seasonal_map(era5_exact["tp_mm_day"], "DJF", 1980, 2024)),
        ("May_DJF_L3_usgs_hcdn6", 5, (8, 9, 10), 1, "qrunoff_mm_day", compute_seasonal_map(usgs_cols["r_hcdn6_aw_mm_day"], "DJF", 1980, 2024)),
    ]:
        m_iy = _collect_members(im, lmonths, col, min_m=3)
        early_x, early_y, late_mems, late_y = [], [], [], []
        for iy in sorted(m_iy):
            ty = iy + yoff
            if ty not in obs_map:
                continue
            if iy <= 1996:
                early_x.append(float(np.mean(m_iy[iy])))
                early_y.append(obs_map[ty])
            elif iy >= 1998 and len(m_iy[iy]) >= 3:
                late_mems.append(m_iy[iy])
                late_y.append(obs_map[ty])
        r_early = float(np.corrcoef(early_x, early_y)[0, 1]) if len(early_x) >= 5 else float("nan")
        late_means = np.array([float(np.mean(m)) for m in late_mems])
        late_ya = np.array(late_y)
        r_late_full = float(np.corrcoef(late_means, late_ya)[0, 1]) if len(late_ya) >= 5 else float("nan")
        # 2000 draws of M=3 subsamples per year
        rs_sub = []
        for _ in range(2000):
            sub_m = np.array([float(np.mean(rng_mc.choice(m, size=3, replace=False))) for m in late_mems])
            rs_sub.append(float(np.corrcoef(sub_m, late_ya)[0, 1]))
        p5, p50, p95 = np.percentile(rs_sub, [5, 50, 95])
        out["era_stratified_and_3mem_subsampling"][tag] = {
            "early_1981_1996_n": len(early_x),
            "early_1981_1996_r": round(r_early, 4),
            "late_1998_2018_n": len(late_ya),
            "late_1998_2018_fullM_r": round(r_late_full, 4),
            "late_sub3_median_r": round(float(p50), 4),
            "late_sub3_p05_p95": [round(float(p5), 4), round(float(p95), 4)],
        }

    # --- 6C. E3SMv3 Niño-3.4 Skill ---
    for im, label, lead_seas, lmonths, yoff in target_specs:
        base_seas = label.replace("_Y2", "")
        obs_n34 = compute_seasonal_map(era5_hydro["nino34_C"], base_seas, 1980, 2025)
        mem_n34 = _collect_members(im, lmonths, "nino34_C", min_m=3)
        xs, ys, yrs = [], [], []
        for iy in sorted(mem_n34):
            ty = iy + yoff
            if ty in obs_n34:
                xs.append(float(np.mean(mem_n34[iy])))
                ys.append(obs_n34[ty])
                yrs.append(ty)
        if len(yrs) >= 15:
            xa, ya, yra = np.asarray(xs), np.asarray(ys), np.asarray(yrs, dtype=np.int64)
            out["enso_skill"][f"init{im:02d}_{label}_L{lead_seas}"] = {
                "year_range": [int(yrs[0]), int(yrs[-1])],
                "bias_C": round(float(np.mean(xa - ya)), 3),
                "corr_vs_era5_nino34": bootstrap_corr_ci(yra, xa, ya, n_boot=n_boot),
            }

    # --- 6D. C8 Teleconnection Attribution: Partial r(| Land_init), Single-Member Equal-Year r,
    #         Physical Slopes (mm/d per C), Era Split, Gulf SST Pathway, External Over-Coupling ---
    for tag, im, lmonths, yoff, base_seas, oni_seas, oni_yoff in [
        ("NovInit_DJF_L1", 11, (2, 3, 4), 1, "DJF", "SON", 0),
        ("MayInit_DJF_L3", 5, (8, 9, 10), 1, "DJF", "MAM", 0),
        ("NovInit_MAM_L2", 11, (5, 6, 7), 1, "MAM", "SON", 0),
    ]:
        mem_n34 = _collect_members(im, lmonths, "nino34_C", min_m=3)
        mem_gulf = _collect_members(im, lmonths, "gulf_C", min_m=3)
        mem_p = _collect_members(im, lmonths, "tp_mm_day", min_m=3)
        mem_r = _collect_members(im, lmonths, "qrunoff_mm_day", min_m=3)
        mem_sw_init = _collect_members(im, (1,), "sw_root_m3m3", min_m=3)
        mem_tws_init = _collect_members(im, (1,), "tws_mm", min_m=3)

        obs_n34_s = compute_seasonal_map(era5_hydro["nino34_C"], base_seas, 1980, 2025)
        obs_gulf_s = compute_seasonal_map(era5_hydro["gulf_sst_C"], base_seas, 1980, 2025)
        obs_p_s = compute_seasonal_map(era5_exact["tp_mm_day"], base_seas, 1980, 2025)
        obs_r_s = compute_seasonal_map(era5_hydro["ro_tot_mm_day"], base_seas, 1980, 2025)

        common_iy = sorted(set(mem_n34) & set(mem_p) & set(mem_r) & set(mem_gulf))
        common_iy = [iy for iy in common_iy if (iy + yoff) in obs_p_s and (iy + yoff) in obs_r_s and (iy + yoff) in obs_n34_s and (iy + oni_yoff, oni_seas) in oni_map]
        yrs_c = np.array([iy + yoff for iy in common_iy], dtype=np.int64)

        em_n34 = np.array([float(np.mean(mem_n34[iy])) for iy in common_iy])
        em_gulf = np.array([float(np.mean(mem_gulf[iy])) for iy in common_iy])
        em_p = np.array([float(np.mean(mem_p[iy])) for iy in common_iy])
        em_r = np.array([float(np.mean(mem_r[iy])) for iy in common_iy])
        obs_n34_v = np.array([obs_n34_s[iy + yoff] for iy in common_iy])
        obs_gulf_v = np.array([obs_gulf_s[iy + yoff] for iy in common_iy])
        obs_p_v = np.array([obs_p_s[iy + yoff] for iy in common_iy])
        obs_r_v = np.array([obs_r_s[iy + yoff] for iy in common_iy])
        oni_v = np.array([oni_map[(iy + oni_yoff, oni_seas)] for iy in common_iy])

        # Equal-year-weighted single-member correlation & slope + year-clustered block bootstrap!
        yr_pairs_p, yr_pairs_r = [], []
        for iy in common_iy:
            ps_n, ps_p, ps_r = [], [], []
            for mem in all_mems:
                vn = [by_im.get((im, iy, mem, lm), {}).get("nino34_C", "") for lm in lmonths]
                vp = [by_im.get((im, iy, mem, lm), {}).get("tp_mm_day", "") for lm in lmonths]
                vr = [by_im.get((im, iy, mem, lm), {}).get("qrunoff_mm_day", "") for lm in lmonths]
                if all(x != "" for x in vn) and all(x != "" for x in vp) and all(x != "" for x in vr):
                    ps_n.append(float(np.mean([float(x) for x in vn])))
                    ps_p.append(float(np.mean([float(x) for x in vp])))
                    ps_r.append(float(np.mean([float(x) for x in vr])))
            yr_pairs_p.append((np.array(ps_n), np.array(ps_p)))
            yr_pairs_r.append((np.array(ps_n), np.array(ps_r)))

        def _eq_yr_single_member_stats(pairs_list: list[tuple[np.ndarray, np.ndarray]]) -> dict[str, Any]:
            def _calc(idxs: np.ndarray) -> tuple[float, float]:
                xs, ys, ws = [], [], []
                for k in idxs:
                    xn, yn = pairs_list[k]
                    m = len(xn)
                    xs.append(xn)
                    ys.append(yn)
                    ws.append(np.full(m, 1.0 / m))
                xa, ya, wa = np.concatenate(xs), np.concatenate(ys), np.concatenate(ws)
                wa /= wa.sum()
                mx, my = float(np.sum(wa * xa)), float(np.sum(wa * ya))
                vx = float(np.sum(wa * (xa - mx) ** 2))
                vy = float(np.sum(wa * (ya - my) ** 2))
                cov = float(np.sum(wa * (xa - mx) * (ya - my)))
                r = cov / math.sqrt(max(vx * vy, 1e-18))
                slope = cov / max(vx, 1e-18)
                return r, slope

            r0, sl0 = _calc(np.arange(len(pairs_list)))
            rng_c = np.random.default_rng(2035)
            bidx = gap_respecting_block_indices(yrs_c, 2, 2000, rng_c)
            rb, slb = [], []
            for row in bidx:
                rr, ss = _calc(row)
                rb.append(rr)
                slb.append(ss)
            r_lo, r_hi = np.percentile(rb, [2.5, 97.5])
            s_lo, s_hi = np.percentile(slb, [2.5, 97.5])
            return {
                "r_eq_year_single_member": round(r0, 4),
                "r_ci": [round(float(r_lo), 4), round(float(r_hi), 4)],
                "slope_mm_day_per_C": round(sl0, 4),
                "slope_ci": [round(float(s_lo), 4), round(float(s_hi), 4)],
            }

        # Physical slopes for ERA5
        era5_slope_p = float(np.cov(obs_n34_v, obs_p_v, ddof=0)[0, 1] / np.var(obs_n34_v))
        era5_slope_r = float(np.cov(obs_n34_v, obs_r_v, ddof=0)[0, 1] / np.var(obs_n34_v))

        # Partial correlation controlling for lead_month=1 initialized land state!
        sw_iy = [iy for iy in common_iy if iy in mem_sw_init and iy in mem_tws_init]
        yrs_sw = np.array([iy + yoff for iy in sw_iy], dtype=np.int64)
        n34_sw = np.array([float(np.mean(mem_n34[iy])) for iy in sw_iy])
        r_sw = np.array([float(np.mean(mem_r[iy])) for iy in sw_iy])
        p_sw = np.array([float(np.mean(mem_p[iy])) for iy in sw_iy])
        sw_init_v = np.array([float(np.mean(mem_sw_init[iy])) for iy in sw_iy])
        tws_init_v = np.array([float(np.mean(mem_tws_init[iy])) for iy in sw_iy])

        # Era-stratified internal coupling
        m_early = np.array([iy <= 1996 for iy in common_iy])
        m_late = np.array([iy >= 1998 for iy in common_iy])

        out["teleconnection_attribution_c8"][tag] = {
            "n_years": len(common_iy),
            "n_years_with_land_init": len(sw_iy),
            "ensmean_r_n34_to_precip": bootstrap_corr_ci(yrs_c, em_n34, em_p, n_boot=n_boot),
            "ensmean_r_n34_to_runoff": bootstrap_corr_ci(yrs_c, em_n34, em_r, n_boot=n_boot),
            "single_member_precip": _eq_yr_single_member_stats(yr_pairs_p),
            "single_member_runoff": _eq_yr_single_member_stats(yr_pairs_r),
            "era5_r_n34_to_precip": bootstrap_corr_ci(yrs_c, obs_n34_v, obs_p_v, n_boot=n_boot),
            "era5_r_n34_to_runoff": bootstrap_corr_ci(yrs_c, obs_n34_v, obs_r_v, n_boot=n_boot),
            "era5_slope_precip_mm_d_C": round(era5_slope_p, 4),
            "era5_slope_runoff_mm_d_C": round(era5_slope_r, 4),
            "land_init_confound_check": {
                "raw_r_n34_to_runoff_on_sw_subset": bootstrap_corr_ci(yrs_sw, n34_sw, r_sw, n_boot=n_boot),
                "r_land_init_sw_to_n34": bootstrap_corr_ci(yrs_sw, sw_init_v, n34_sw, n_boot=n_boot),
                "r_land_init_sw_to_runoff": bootstrap_corr_ci(yrs_sw, sw_init_v, r_sw, n_boot=n_boot),
                "partial_r_n34_to_runoff_given_sw_init": partial_corr_ci(yrs_sw, n34_sw, r_sw, sw_init_v, n_boot=n_boot),
                "partial_r_n34_to_runoff_given_tws_init": partial_corr_ci(yrs_sw, n34_sw, r_sw, tws_init_v, n_boot=n_boot),
                "partial_r_n34_to_runoff_given_precip": partial_corr_ci(yrs_sw, n34_sw, r_sw, p_sw, n_boot=n_boot),
            },
            "gulf_sst_pathway": {
                "e3sm_r_n34_to_gulf": bootstrap_corr_ci(yrs_c, em_n34, em_gulf, n_boot=n_boot),
                "e3sm_r_gulf_to_precip": bootstrap_corr_ci(yrs_c, em_gulf, em_p, n_boot=n_boot),
                "era5_r_n34_to_gulf": bootstrap_corr_ci(yrs_c, obs_n34_v, obs_gulf_v, n_boot=n_boot),
                "era5_r_gulf_to_precip": bootstrap_corr_ci(yrs_c, obs_gulf_v, obs_p_v, n_boot=n_boot),
            },
            "external_coupling": {
                "obs_oni_to_e3sm_precip_r": bootstrap_corr_ci(yrs_c, oni_v, em_p, n_boot=n_boot),
                "obs_oni_to_era5_precip_r": bootstrap_corr_ci(yrs_c, oni_v, obs_p_v, n_boot=n_boot),
                "obs_oni_to_e3sm_runoff_r": bootstrap_corr_ci(yrs_c, oni_v, em_r, n_boot=n_boot),
                "obs_oni_to_era5_runoff_r": bootstrap_corr_ci(yrs_c, oni_v, obs_r_v, n_boot=n_boot),
            },
            "era_stratified_ensmean_r": {
                "early_1981_1996_precip": round(float(np.corrcoef(em_n34[m_early], em_p[m_early])[0, 1]), 4) if int(m_early.sum()) >= 5 else None,
                "early_1981_1996_runoff": round(float(np.corrcoef(em_n34[m_early], em_r[m_early])[0, 1]), 4) if int(m_early.sum()) >= 5 else None,
                "late_1998_2018_precip": round(float(np.corrcoef(em_n34[m_late], em_p[m_late])[0, 1]), 4) if int(m_late.sum()) >= 5 else None,
                "late_1998_2018_runoff": round(float(np.corrcoef(em_n34[m_late], em_r[m_late])[0, 1]), 4) if int(m_late.sum()) >= 5 else None,
            },
        }

    # --- 6E. C7 Strictly Common-Period, Issue-Date-Matched Head-to-Head Tests ---
    # (1) DJF Precip (1983-2019, N=36): JAS-ONI (Oct-1), ASO-ONI (Nov-1), SON-ONI (Dec-1),
    #     CFSv2 Oct-L1 EMOS, E3SM Nov-L1 EMOS (hetero), E3SM May-L3 EMOS (hetero)
    mem_nov_tp = _collect_members(11, (2, 3, 4), "tp_mm_day", min_m=3)
    mem_may_tp = _collect_members(5, (8, 9, 10), "tp_mm_day", min_m=3)
    era5_djf_tp = compute_seasonal_map(era5_exact["tp_mm_day"], "DJF", 1983, 2024)
    common_p = sorted(
        ty for ty in era5_djf_tp
        if (ty - 1) in mem_nov_tp and (ty - 1) in mem_may_tp and ty in cfsv2_djf
        and (ty - 1, "JAS") in oni_map and (ty - 1, "ASO") in oni_map and (ty - 1, "SON") in oni_map and (ty - 1, "FMA") in oni_map
    )
    yrs_p = np.asarray(common_p, dtype=np.int64)
    yp = np.asarray([era5_djf_tp[y] for y in common_p])
    m_nov_p = np.asarray([len(mem_nov_tp[y - 1]) for y in common_p], dtype=float)
    s2_nov_p = np.asarray([float(np.var(mem_nov_tp[y - 1], ddof=1)) for y in common_p], dtype=float)
    m_may_p = np.asarray([len(mem_may_tp[y - 1]) for y in common_p], dtype=float)
    s2_may_p = np.asarray([float(np.var(mem_may_tp[y - 1], ddof=1)) for y in common_p], dtype=float)

    h2h_p: dict[str, Any] = {"n_years": len(common_p), "year_range": [int(yrs_p[0]), int(yrs_p[-1])]}
    for reg in ("frozen", "detrended_y"):
        cv_fma = evaluate_blocked_cv_v2(yrs_p, np.array([[oni_map[(y - 1, "FMA")]] for y in common_p]), yp, regime=reg, model_kind="ordinal", n_boot=n_boot, include_rev=False)
        cv_jas = evaluate_blocked_cv_v2(yrs_p, np.array([[oni_map[(y - 1, "JAS")]] for y in common_p]), yp, regime=reg, model_kind="ordinal", n_boot=n_boot, include_rev=False)
        cv_aso = evaluate_blocked_cv_v2(yrs_p, np.array([[oni_map[(y - 1, "ASO")]] for y in common_p]), yp, regime=reg, model_kind="ordinal", n_boot=n_boot, include_rev=False)
        cv_son = evaluate_blocked_cv_v2(yrs_p, np.array([[oni_map[(y - 1, "SON")]] for y in common_p]), yp, regime=reg, model_kind="ordinal", n_boot=n_boot, include_rev=False)
        cv_cfs = evaluate_blocked_cv_v2(yrs_p, np.array([[cfsv2_djf[y]] for y in common_p]), yp, regime=reg, model_kind="emos", n_boot=n_boot, include_rev=False)
        cv_e3n = evaluate_blocked_cv_v2(yrs_p, np.array([[float(np.mean(mem_nov_tp[y - 1]))] for y in common_p]), yp, regime=reg, model_kind="emos", n_boot=n_boot, include_rev=False, M_arr=m_nov_p, S2_arr=s2_nov_p)
        cv_e3m = evaluate_blocked_cv_v2(yrs_p, np.array([[float(np.mean(mem_may_tp[y - 1]))] for y in common_p]), yp, regime=reg, model_kind="emos", n_boot=n_boot, include_rev=False, M_arr=m_may_p, S2_arr=s2_may_p)
        oy, oref = np.array(cv_son["oof_y"]), np.array(cv_son["oof_ref"])
        h2h_p[reg] = {
            "fma_oni_may1": strip_oof(cv_fma),
            "jas_oni_oct1": strip_oof(cv_jas),
            "aso_oni_nov1": strip_oof(cv_aso),
            "son_oni_dec1": strip_oof(cv_son),
            "cfsv2_oct_l1": strip_oof(cv_cfs),
            "e3sm_nov_l1": strip_oof(cv_e3n),
            "e3sm_may_l3": strip_oof(cv_e3m),
            "cfsv2_vs_jas_oct1": paired_bootstrap_diff(yrs_p, oy, np.array(cv_cfs["oof_proba"]), np.array(cv_jas["oof_proba"]), oref, n_boot=n_boot),
            "e3sm_nov_vs_aso_nov1": paired_bootstrap_diff(yrs_p, oy, np.array(cv_e3n["oof_proba"]), np.array(cv_aso["oof_proba"]), oref, n_boot=n_boot),
            "e3sm_may_vs_fma_may1": paired_bootstrap_diff(yrs_p, oy, np.array(cv_e3m["oof_proba"]), np.array(cv_fma["oof_proba"]), oref, n_boot=n_boot),
            "son_vs_cfsv2": paired_bootstrap_diff(yrs_p, oy, np.array(cv_son["oof_proba"]), np.array(cv_cfs["oof_proba"]), oref, n_boot=n_boot),
        }
    out["matched_head_to_head_c7"]["djf_precip"] = h2h_p

    # (2) DJF Hydrology Common-Period Matched Head-to-Head (ERA5 ro_tot, USGS HCDN-6 AW, USGS 3-Gauge AW)
    mem_nov_ro = _collect_members(11, (2, 3, 4), "qrunoff_mm_day", min_m=3)
    mem_may_ro = _collect_members(5, (8, 9, 10), "qrunoff_mm_day", min_m=3)
    swr_maps = {w: compute_window_map(era5_hydro["soil_root"], CUSTOM_WINDOWS[w], 1980, 2025) for w in ("FMA_prev", "MAM_prev", "JAS_prev", "ASO_prev", "SON_prev")}
    sw4_maps = {w: compute_window_map(era5_hydro["sw4_tva"], CUSTOM_WINDOWS[w], 1980, 2025) for w in ("FMA_prev", "MAM_prev", "JAS_prev", "ASO_prev", "SON_prev")}

    for h_label, target_monthly in [
        ("era5_ro_tot", era5_hydro["ro_tot_mm_day"]),
        ("usgs_hcdn6_aw", usgs_cols["r_hcdn6_aw_mm_day"]),
        ("usgs_3gauge_aw", usgs_cols["r_3gauge_aw_mm_day"]),
        ("usgs_3gauge_eq", usgs_cols["r_3gauge_eq_mm_day"]),
    ]:
        t_djf = compute_seasonal_map(target_monthly, "DJF", 1981, 2024)
        q_maps = {w: compute_window_map(target_monthly, CUSTOM_WINDOWS[w], 1980, 2025) for w in ("FMA_prev", "MAM_prev", "ASO_prev", "SON_prev")}
        common_h = sorted(
            ty for ty in t_djf
            if (ty - 1) in mem_nov_ro and (ty - 1) in mem_may_ro
            and all(ty in swr_maps[w] and ty in sw4_maps[w] for w in ("FMA_prev", "MAM_prev", "ASO_prev", "SON_prev"))
            and all(ty in q_maps[w] for w in ("FMA_prev", "MAM_prev", "ASO_prev", "SON_prev"))
            and all((ty - 1, tk) in oni_map for tk in ("FMA", "MAM", "ASO", "SON"))
        )
        yrs_h = np.asarray(common_h, dtype=np.int64)
        yh = np.asarray([t_djf[y] for y in common_h])
        m_n = np.asarray([len(mem_nov_ro[y - 1]) for y in common_h], dtype=float)
        s2_n = np.asarray([float(np.var(mem_nov_ro[y - 1], ddof=1)) for y in common_h], dtype=float)
        m_m = np.asarray([len(mem_may_ro[y - 1]) for y in common_h], dtype=float)
        s2_m = np.asarray([float(np.var(mem_may_ro[y - 1], ddof=1)) for y in common_h], dtype=float)

        hblk: dict[str, Any] = {"n_years": len(common_h), "year_range": [int(yrs_h[0]), int(yrs_h[-1])]}
        for reg_stat, reg_dyn in [("frozen", "frozen"), ("detrended_xy", "detrended_y")]:
            # May-1 Lead-3 issue-matched baselines vs E3SM May-L3
            c_fma_oni = evaluate_blocked_cv_v2(yrs_h, np.array([[oni_map[(y - 1, "FMA")]] for y in common_h]), yh, regime=reg_stat, model_kind="ordinal", n_boot=n_boot, include_rev=False)
            c_fma_os = evaluate_blocked_cv_v2(yrs_h, np.array([[oni_map[(y - 1, "FMA")], swr_maps["FMA_prev"][y], sw4_maps["FMA_prev"][y]] for y in common_h]), yh, regime=reg_stat, model_kind="ordinal", n_boot=n_boot, include_rev=False)
            c_fma_oq = evaluate_blocked_cv_v2(yrs_h, np.array([[oni_map[(y - 1, "FMA")], q_maps["FMA_prev"][y]] for y in common_h]), yh, regime=reg_stat, model_kind="ordinal", n_boot=n_boot, include_rev=False)
            c_mam_q = evaluate_blocked_cv_v2(yrs_h, np.array([[q_maps["MAM_prev"][y]] for y in common_h]), yh, regime=reg_stat, model_kind="ordinal", n_boot=n_boot, include_rev=False)
            c_e3_may = evaluate_blocked_cv_v2(yrs_h, np.array([[float(np.mean(mem_may_ro[y - 1]))] for y in common_h]), yh, regime=reg_dyn, model_kind="emos", n_boot=n_boot, include_rev=True, M_arr=m_m, S2_arr=s2_m)

            # Nov-1 Lead-1 issue-matched (ASO) & Dec-1 (SON) baselines vs E3SM Nov-L1
            c_aso_os = evaluate_blocked_cv_v2(yrs_h, np.array([[oni_map[(y - 1, "ASO")], swr_maps["ASO_prev"][y], sw4_maps["ASO_prev"][y]] for y in common_h]), yh, regime=reg_stat, model_kind="ordinal", n_boot=n_boot, include_rev=False)
            c_aso_oq = evaluate_blocked_cv_v2(yrs_h, np.array([[oni_map[(y - 1, "ASO")], q_maps["ASO_prev"][y]] for y in common_h]), yh, regime=reg_stat, model_kind="ordinal", n_boot=n_boot, include_rev=False)
            c_son_os = evaluate_blocked_cv_v2(yrs_h, np.array([[oni_map[(y - 1, "SON")], swr_maps["SON_prev"][y], sw4_maps["SON_prev"][y]] for y in common_h]), yh, regime=reg_stat, model_kind="ordinal", n_boot=n_boot, include_rev=False)
            c_son_oq = evaluate_blocked_cv_v2(yrs_h, np.array([[oni_map[(y - 1, "SON")], q_maps["SON_prev"][y]] for y in common_h]), yh, regime=reg_stat, model_kind="ordinal", n_boot=n_boot, include_rev=False)
            c_e3_nov = evaluate_blocked_cv_v2(yrs_h, np.array([[float(np.mean(mem_nov_ro[y - 1]))] for y in common_h]), yh, regime=reg_dyn, model_kind="emos", n_boot=n_boot, include_rev=True, M_arr=m_n, S2_arr=s2_n)

            oy, oref = np.array(c_e3_may["oof_y"]), np.array(c_e3_may["oof_ref"])
            r_tag = "frozen" if reg_dyn == "frozen" else "detrended"
            hblk[r_tag] = {
                "may1_fma_oni": strip_oof(c_fma_oni),
                "may1_fma_oni_soil": strip_oof(c_fma_os),
                "may1_fma_oni_q": strip_oof(c_fma_oq),
                "may_mam_q_pers": strip_oof(c_mam_q),
                "e3sm_may_l3_emos": strip_oof(c_e3_may),
                "nov1_aso_oni_soil": strip_oof(c_aso_os),
                "nov1_aso_oni_q": strip_oof(c_aso_oq),
                "dec1_son_oni_soil": strip_oof(c_son_os),
                "dec1_son_oni_q": strip_oof(c_son_oq),
                "e3sm_nov_l1_emos": strip_oof(c_e3_nov),
                "p_e3sm_may_vs_fma_oni": paired_bootstrap_diff(yrs_h, oy, np.array(c_e3_may["oof_proba"]), np.array(c_fma_oni["oof_proba"]), oref, n_boot=n_boot),
                "p_e3sm_may_vs_fma_oni_soil": paired_bootstrap_diff(yrs_h, oy, np.array(c_e3_may["oof_proba"]), np.array(c_fma_os["oof_proba"]), oref, n_boot=n_boot),
                "p_e3sm_may_vs_fma_oni_q": paired_bootstrap_diff(yrs_h, oy, np.array(c_e3_may["oof_proba"]), np.array(c_fma_oq["oof_proba"]), oref, n_boot=n_boot),
                "p_e3sm_nov_vs_aso_oni_soil": paired_bootstrap_diff(yrs_h, oy, np.array(c_e3_nov["oof_proba"]), np.array(c_aso_os["oof_proba"]), oref, n_boot=n_boot),
                "p_e3sm_nov_vs_aso_oni_q": paired_bootstrap_diff(yrs_h, oy, np.array(c_e3_nov["oof_proba"]), np.array(c_aso_oq["oof_proba"]), oref, n_boot=n_boot),
            }
        out["matched_head_to_head_c7"][h_label] = hblk

    return out


# ===========================================================================
# 7. Main Execution
# ===========================================================================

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


def main() -> int:
    t0 = time.time()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    n_boot = 5000

    era5_exact = load_monthly_csv(ERA5_EXACT_CSV)
    era5_hydro = load_monthly_csv(ERA5_HYDRO_CSV)
    daymet_cols = load_monthly_csv(DAYMET_CSV)
    usgs_cols = build_additional_usgs_composites(load_monthly_csv(USGS_EXPANDED_CSV))
    oni_cpc, oni_causal30 = parse_oni_cpc(ONI_TXT)
    nao_monthly = parse_psl_matrix(NAO_TXT)

    cfsv2_djf, cfsv2_mam = {}, {}
    with CFSV2_CSV.open("r", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            ty = int(r["target_year"])
            cfsv2_djf[ty] = float(r["djf_anom_mm_day"])
            cfsv2_mam[ty] = float(r["mam_anom_mm_day"])

    print(f"[{time.time()-t0:5.1f}s] Loaded all staged datasets (8 USGS gauges + exact/hydro ERA5 + Daymet + CFSv2 + E3SMv3).")

    summary: dict[str, Any] = {
        "metadata": {
            "version": "v2_mac_revision",
            "n_boot": n_boot,
            "bootstrap": "gap_respecting_moving_block (no circular wrap, no gap bridging)",
            "stat_model": "L2_ordinal_proportional_odds_logistic (purged 5-fold inner blocked CV, inner-fold scaling)",
            "reference_clim": "exact_uniform_terciles_(1/3,1/3,1/3)",
            "emos_dynamical": "M_i_and_spread_aware_Normal_Quantile_EMOS_b_ge_0_exact_b0_invariance",
            "box_area_km2": 361497.0,
            "tva_watershed_km2": 105930.0,
            "box_to_tva_ratio": 3.41,
        },
        "c3_boundary_audit": run_c3_boundary_audit(era5_exact, era5_hydro),
        "nonstationarity_audit": {},
        "c1_nao_factorial_and_normals": {},
        "c1_all_seasons_normal_lag_bias": {},
        "blocked_cv_atmospheric": {},
        "c7_oni_causal30_check": {},
        "blocked_cv_era5_runoff": {},
        "c3_boundary_free_sensitivity": {},
        "c5_bootstrap_and_kfold_sensitivity": {},
        "cfsv2_diagnostics_c7": {},
        "e3sm_s2s2d": {},
    }

    # =========================================================================
    # A. Non-Stationarity Audit (ERA5, Daymet, ERA5_Hydro, + ALL 8 USGS Gauges & Composites) [C2]
    # =========================================================================
    def _audit_series(monthly_map: dict[tuple[int, int], float], seas: str) -> dict[str, Any]:
        s = compute_seasonal_map(monthly_map, seas, 1983, 2024)
        yrs = np.asarray(sorted(s), dtype=np.int64)
        vals = np.asarray([s[int(y)] for y in yrs], dtype=np.float64)
        slope, _ = np.polyfit(yrs.astype(float), vals, 1)
        # Bootstrap CI for decadal slope
        rng_s = np.random.default_rng(2040)
        bidx = gap_respecting_block_indices(yrs, 2, 2000, rng_s)
        sl_b = []
        for row in bidx:
            yb = yrs[row].astype(float)
            vb = vals[row]
            if np.std(yb) > 1e-8:
                sl_b.append(float(np.polyfit(yb, vb, 1)[0] * 10.0))
        slo_lo, slo_hi = np.percentile(sl_b, [2.5, 97.5])
        early = vals[yrs <= 2007]
        late = vals[(yrs >= 2009) & (yrs <= 2023)]
        q1, q2 = np.percentile(early, [100.0 / 3.0, 200.0 / 3.0])
        lab = np.where(late < q1, 0, np.where(late > q2, 2, 1))
        return {
            "n_total": int(len(yrs)),
            "n_early": int(len(early)),
            "n_late": int(len(late)),
            "early_mean_1983_2007": round(float(np.mean(early)), 4),
            "late_mean_2009_2023": round(float(np.mean(late)), 4),
            "shift_late_minus_early": round(float(np.mean(late) - np.mean(early)), 4),
            "trend_per_decade": round(float(slope * 10.0), 4),
            "trend_ci_95": [round(float(slo_lo), 4), round(float(slo_hi), 4)],
            "late_frozen_counts": np.bincount(lab, minlength=3).tolist(),
        }

    for ds_name, cols, vlist in [
        ("ERA5_Exact", era5_exact, [("precip", "tp_mm_day"), ("temp", "t2m_C")]),
        ("Daymet", daymet_cols, [("precip", "tp_mm_day"), ("temp", "t2m_C")]),
        ("ERA5_Hydro", era5_hydro, [("ro_tot", "ro_tot_mm_day"), ("ssro", "ssro_mm_day"), ("sro", "sro_mm_day"), ("soil_root", "soil_root"), ("sw4", "sw4_tva")]),
    ]:
        summary["nonstationarity_audit"][ds_name] = {
            f"{seas}_{v}": _audit_series(cols[c], seas) for seas in SEASONS for v, c in vlist
        }

    usgs_audit_targets = [(s["short"], f"r_{s['id']}_mm_day") for s in USGS_SITES] + [
        ("Comp_3Gauge_Eq", "r_3gauge_eq_mm_day"),
        ("Comp_3Gauge_AW", "r_3gauge_aw_mm_day"),
        ("Comp_HCDN6_AW", "r_hcdn6_aw_mm_day"),
        ("Comp_All8_Avail_AW", "r_all8_avail_aw_mm_day"),
        ("Subbasin_East_AW", "r_east_aw_mm_day"),
        ("Subbasin_CentralWest_AW", "r_central_west_aw_mm_day"),
    ]
    summary["nonstationarity_audit"]["USGS"] = {
        f"{seas}_{gname}": _audit_series(usgs_cols[gcol], seas)
        for seas in SEASONS for gname, gcol in usgs_audit_targets
    }
    print(f"[{time.time()-t0:5.1f}s] Completed non-stationarity audit (incl. 8 USGS gauges & ERA5 drift contrast).")

    # =========================================================================
    # B. C1: 2x2 Factorial Ablation (Multinomial vs Ordinal vs EMOS) + W=10..30 vs Expanding Linear
    # =========================================================================
    nao_djf = compute_seasonal_map(nao_monthly, "DJF", 1983, 2023)
    for ds_name, cols in [("ERA5", era5_exact), ("Daymet", daymet_cols)]:
        s_t = compute_seasonal_map(cols["t2m_C"], "DJF", 1983, 2023)
        s_p = compute_seasonal_map(cols["tp_mm_day"], "DJF", 1983, 2023)
        c_t = sorted(set(s_t) & set(nao_djf))
        yrs_t = np.asarray(c_t, dtype=np.int64)
        yt = np.asarray([s_t[y] for y in c_t])
        xt = np.asarray([[nao_djf[y]] for y in c_t])

        c_p = sorted(y for y in s_p if (y - 1, "SON") in oni_cpc)
        yrs_p = np.asarray(c_p, dtype=np.int64)
        yp = np.asarray([s_p[y] for y in c_p])
        xp = np.asarray([[oni_cpc[(y - 1, "SON")]] for y in c_p])

        # 2x2 factorial for DJF Lead-0 NAO -> T2m across all 3 model specifications (consistent 1-yr purge!)
        fact: dict[str, Any] = {}
        for mkind in ("multinomial", "ordinal", "emos"):
            fact[mkind] = {
                "FF_FrozenNorm_FrozenModel": evaluate_prospective_normal_regime(yrs_t, xt, yt, normal_mode="frozen", model_mode="frozen", model_kind=mkind, purge_years=1, n_boot=n_boot),
                "FR_FrozenNorm_RollingModel": evaluate_prospective_normal_regime(yrs_t, xt, yt, normal_mode="frozen", model_mode="rolling", model_kind=mkind, window_years=25, purge_years=1, n_boot=n_boot),
                "RF_RollingNorm_FrozenModel": evaluate_prospective_normal_regime(yrs_t, xt, yt, normal_mode="rolling", model_mode="frozen", model_kind=mkind, window_years=25, purge_years=1, n_boot=n_boot),
                "RR_RollingNorm_RollingModel": evaluate_prospective_normal_regime(yrs_t, xt, yt, normal_mode="rolling", model_mode="rolling", model_kind=mkind, window_years=25, purge_years=1, n_boot=n_boot),
            }

        # Window sweep W in {10, 15, 20, 25, 30} + Static Detrend vs Causal Expanding Linear-Trend (Ordinal!)
        sweep_nao, sweep_oni = {}, {}
        for W in (10, 15, 20, 25, 30):
            sweep_nao[f"rolling_W{W}"] = evaluate_prospective_normal_regime(yrs_t, xt, yt, normal_mode="rolling", model_mode="rolling", model_kind="ordinal", window_years=W, purge_years=1, n_boot=n_boot)
            sweep_oni[f"rolling_W{W}"] = evaluate_prospective_normal_regime(yrs_p, xp, yp, normal_mode="rolling", model_mode="rolling", model_kind="ordinal", window_years=W, purge_years=1, n_boot=n_boot)

        sweep_nao["frozen_1983_2007"] = fact["ordinal"]["FF_FrozenNorm_FrozenModel"]
        sweep_nao["static_detrend_1983_2007"] = evaluate_prospective_normal_regime(yrs_t, xt, yt, normal_mode="static_detrend", model_mode="frozen", model_kind="ordinal", purge_years=1, n_boot=n_boot)
        sweep_nao["causal_expanding_linear"] = evaluate_prospective_normal_regime(yrs_t, xt, yt, normal_mode="expanding_linear", model_mode="expanding", model_kind="ordinal", purge_years=1, n_boot=n_boot)

        sweep_oni["frozen_1983_2007"] = evaluate_prospective_normal_regime(yrs_p, xp, yp, normal_mode="frozen", model_mode="frozen", model_kind="ordinal", purge_years=1, n_boot=n_boot)
        sweep_oni["static_detrend_1983_2007"] = evaluate_prospective_normal_regime(yrs_p, xp, yp, normal_mode="static_detrend", model_mode="frozen", model_kind="ordinal", purge_years=1, n_boot=n_boot)
        sweep_oni["causal_expanding_linear"] = evaluate_prospective_normal_regime(yrs_p, xp, yp, normal_mode="expanding_linear", model_mode="expanding", model_kind="ordinal", purge_years=1, n_boot=n_boot)

        summary["c1_nao_factorial_and_normals"][ds_name] = {
            "corr_all_1983_2023": round(float(np.corrcoef(xt[:, 0], yt)[0, 1]), 4),
            "corr_train_le2007": round(float(np.corrcoef(xt[yrs_t <= 2007, 0], yt[yrs_t <= 2007])[0, 1]), 4),
            "corr_test_ge2009": round(float(np.corrcoef(xt[yrs_t >= 2009, 0], yt[yrs_t >= 2009])[0, 1]), 4),
            "factorial_2x2_djf_nao_lead0": fact,
            "normal_sweep_djf_nao_lead0_ordinal": sweep_nao,
            "normal_sweep_djf_oni_precip_lead1_ordinal": sweep_oni,
        }

        # Aggregate 60-season-year lag-bias count check (2009-2023 x 4 seasons) for T2m & Precip
        lag_blk: dict[str, Any] = {}
        for var, col in [("temp", "t2m_C"), ("precip", "tp_mm_day")]:
            tot_counts = {k: np.zeros(3, dtype=int) for k in ("frozen", "rolling_W10", "rolling_W15", "rolling_W20", "rolling_W25", "rolling_W30", "expanding_linear")}
            for seas in SEASONS:
                s_map = compute_seasonal_map(cols[col], seas, 1983, 2023)
                syrs = np.asarray(sorted(s_map), dtype=np.int64)
                svals = np.asarray([s_map[int(y)] for y in syrs], dtype=float)
                for i, ty in enumerate(syrs):
                    if not (2009 <= ty <= 2023):
                        continue
                    # Frozen
                    mf = syrs <= 2007
                    qf1, qf2 = np.percentile(svals[mf], [100 / 3, 200 / 3])
                    tot_counts["frozen"][0 if svals[i] < qf1 else (2 if svals[i] > qf2 else 1)] += 1
                    # Rolling W (purged [t-W-1, t-2])
                    for W in (10, 15, 20, 25, 30):
                        mr = (syrs >= ty - W - 1) & (syrs <= ty - 2)
                        qr1, qr2 = np.percentile(svals[mr], [100 / 3, 200 / 3])
                        tot_counts[f"rolling_W{W}"][0 if svals[i] < qr1 else (2 if svals[i] > qr2 else 1)] += 1
                    # Causal expanding linear trend (purged <= t-2)
                    me = syrs <= ty - 2
                    sl, ic = np.polyfit(syrs[me].astype(float), svals[me], 1)
                    an = svals - (sl * syrs.astype(float) + ic)
                    qe1, qe2 = np.percentile(an[me], [100 / 3, 200 / 3])
                    tot_counts["expanding_linear"][0 if an[i] < qe1 else (2 if an[i] > qe2 else 1)] += 1
            lag_blk[var] = {k: v.tolist() for k, v in tot_counts.items()}
        summary["c1_all_seasons_normal_lag_bias"][ds_name] = lag_blk

    print(f"[{time.time()-t0:5.1f}s] Completed C1 2x2 factorial & W=10..30 / causal linear-trend normal benchmarks.")

    # =========================================================================
    # C. Atmospheric Blocked CV (All 4 Seasons x Leads 1..4, Ordinal Logistic + BH-FDR + Causal ONI Check)
    # =========================================================================
    nao_seas_cache = {s: compute_seasonal_map(nao_monthly, s, 1980, 2025) for s in SEASONS}
    sw_root_cache = {s: compute_seasonal_map(era5_hydro["soil_root"], s, 1980, 2025) for s in SEASONS}
    sw4_cache = {s: compute_seasonal_map(era5_hydro["sw4_tva"], s, 1980, 2025) for s in SEASONS}

    for ds_name, cols in [("ERA5", era5_exact), ("Daymet", daymet_cols)]:
        summary["blocked_cv_atmospheric"][ds_name] = {}
        pers_cache = {
            (var, s): compute_seasonal_map(cols[col], s, 1980, 2024)
            for var, col in [("precip", "tp_mm_day"), ("temp", "t2m_C")] for s in SEASONS
        }
        fdr_keys, fdr_p1, fdr_p2 = [], [], []
        for seas in SEASONS:
            for var, col in [("precip", "tp_mm_day"), ("temp", "t2m_C")]:
                y_ser = compute_seasonal_map(cols[col], seas, 1983, 2024)
                for lead in (1, 2, 3, 4):
                    yrs_l, xm_l, xp_l, y_l = [], [], [], []
                    for ty in sorted(y_ser):
                        iy, iseas = shift_season(seas, ty, lead)
                        if (iy, iseas) not in oni_cpc or iy not in nao_seas_cache[iseas] or iy not in pers_cache[(var, iseas)]:
                            continue
                        yrs_l.append(ty)
                        xm_l.append([oni_cpc[(iy, iseas)] if var == "precip" else nao_seas_cache[iseas][iy]])
                        xp_l.append([pers_cache[(var, iseas)][iy]])
                        y_l.append(y_ser[ty])
                    yrs_a = np.asarray(yrs_l, dtype=np.int64)
                    y_a = np.asarray(y_l, dtype=np.float64)
                    Xm = np.asarray(xm_l, dtype=np.float64)
                    Xp = np.asarray(xp_l, dtype=np.float64)
                    for reg in ("frozen", "detrended_xy"):
                        k = f"{seas}_{var}_L{lead}_{reg}"
                        rm = evaluate_blocked_cv_v2(yrs_a, Xm, y_a, regime=reg, model_kind="ordinal", n_boot=n_boot, include_rev=(lead == 1 or (seas == "DJF" and var == "precip")))
                        rp = evaluate_blocked_cv_v2(yrs_a, Xp, y_a, regime=reg, model_kind="ordinal", n_boot=n_boot, include_rev=False)
                        summary["blocked_cv_atmospheric"][ds_name][k] = {
                            "n": int(len(yrs_a)),
                            "main_predictor": "ONI" if var == "precip" else "NAO",
                            "ordinal_main": strip_oof(rm),
                            "ordinal_persistence": strip_oof(rp),
                            "main_vs_persistence": paired_bootstrap_diff(yrs_a, np.array(rm["oof_y"]), np.array(rm["oof_proba"]), np.array(rp["oof_proba"]), np.array(rm["oof_ref"]), n_boot=n_boot),
                        }
                        if reg == "detrended_xy":
                            fdr_keys.append(k)
                            fdr_p1.append(rm["rpss"]["p_one_sided"])
                            fdr_p2.append(rm["rpss"]["p_two_sided"])
        q1s, q2s = bh_fdr(fdr_p1), bh_fdr(fdr_p2)
        for k, q1, q2 in zip(fdr_keys, q1s, q2s):
            summary["blocked_cv_atmospheric"][ds_name][k]["bh_fdr_m32"] = {"rpss_q_one": q1, "rpss_q_two": q2}

    # C7: Strictly causal trailing-30yr Niño-3.4 vs centered CPC ONI sensitivity check on DJF Precip & USGS DJF Q
    for lbl, m_map in [
        ("ERA5_DJF_Precip_L1", era5_exact["tp_mm_day"]),
        ("Daymet_DJF_Precip_L1", daymet_cols["tp_mm_day"]),
        ("USGS_HCDN6_AW_DJF_Q_L1", usgs_cols["r_hcdn6_aw_mm_day"]),
    ]:
        s_map = compute_seasonal_map(m_map, "DJF", 1983, 2024)
        common = sorted(y for y in s_map if (y - 1, "SON") in oni_cpc and (y - 1, "SON") in oni_causal30)
        ya = np.asarray(common, dtype=np.int64)
        yv = np.asarray([s_map[y] for y in common])
        x_cpc = np.asarray([[oni_cpc[(y - 1, "SON")]] for y in common])
        x_c30 = np.asarray([[oni_causal30[(y - 1, "SON")]] for y in common])
        r_cpc = evaluate_blocked_cv_v2(ya, x_cpc, yv, regime="detrended_xy", model_kind="ordinal", n_boot=n_boot, include_rev=False)
        r_c30 = evaluate_blocked_cv_v2(ya, x_c30, yv, regime="detrended_xy", model_kind="ordinal", n_boot=n_boot, include_rev=False)
        summary["c7_oni_causal30_check"][lbl] = {
            "r_cpc_vs_causal30": round(float(np.corrcoef(x_cpc[:, 0], x_c30[:, 0])[0, 1]), 5),
            "cpc_oni_rpss": r_cpc["rpss"],
            "causal30_nino34_rpss": r_c30["rpss"],
        }
    print(f"[{time.time()-t0:5.1f}s] Completed atmospheric CV + BH-FDR + causal trailing-30yr ONI check.")

    # =========================================================================
    # D. ERA5 Runoff Blocked CV (4 Seasons x 3 Vars x 4 Leads, Ordinal + Symmetric Detrend + BH-FDR)
    # =========================================================================
    runoff_vars = [("ro_tot", "ro_tot_mm_day"), ("ssro", "ssro_mm_day"), ("sro", "sro_mm_day")]
    runoff_cache = {(v, s): compute_seasonal_map(era5_hydro[c], s, 1980, 2025) for v, c in runoff_vars for s in SEASONS}
    ro_fdr_keys, ro_soil_p1, ro_comb_p1, ro_comb_p2, ro_vsoni_p, ro_vspers_p = [], [], [], [], [], []
    for seas in SEASONS:
        for var, col in runoff_vars:
            y_ser = compute_seasonal_map(era5_hydro[col], seas, 1983, 2024)
            for lead in (1, 2, 3, 4):
                yrs_l, xo_l, xs_l, xb_l, xp_l, y_l = [], [], [], [], [], []
                for ty in sorted(y_ser):
                    iy, iseas = shift_season(seas, ty, lead)
                    if (iy, iseas) not in oni_cpc or iy not in sw_root_cache[iseas] or iy not in sw4_cache[iseas] or iy not in runoff_cache[(var, iseas)]:
                        continue
                    yrs_l.append(ty)
                    xo_l.append([oni_cpc[(iy, iseas)]])
                    xs_l.append([sw_root_cache[iseas][iy], sw4_cache[iseas][iy]])
                    xb_l.append([oni_cpc[(iy, iseas)], sw_root_cache[iseas][iy], sw4_cache[iseas][iy]])
                    xp_l.append([runoff_cache[(var, iseas)][iy]])
                    y_l.append(y_ser[ty])
                yrs_a = np.asarray(yrs_l, dtype=np.int64)
                y_a = np.asarray(y_l, dtype=np.float64)
                Xo, Xs, Xb, Xp = np.asarray(xo_l), np.asarray(xs_l), np.asarray(xb_l), np.asarray(xp_l)
                for reg in ("frozen", "detrended_xy"):
                    k = f"{seas}_{var}_L{lead}_{reg}"
                    inc_rev = (lead == 1)
                    ro = evaluate_blocked_cv_v2(yrs_a, Xo, y_a, regime=reg, model_kind="ordinal", n_boot=n_boot, include_rev=False)
                    rs = evaluate_blocked_cv_v2(yrs_a, Xs, y_a, regime=reg, model_kind="ordinal", n_boot=n_boot, include_rev=inc_rev)
                    rb = evaluate_blocked_cv_v2(yrs_a, Xb, y_a, regime=reg, model_kind="ordinal", n_boot=n_boot, include_rev=inc_rev)
                    rp = evaluate_blocked_cv_v2(yrs_a, Xp, y_a, regime=reg, model_kind="ordinal", n_boot=n_boot, include_rev=False)
                    p_oni = paired_bootstrap_diff(yrs_a, np.array(rb["oof_y"]), np.array(rb["oof_proba"]), np.array(ro["oof_proba"]), np.array(rb["oof_ref"]), n_boot=n_boot)
                    p_pers = paired_bootstrap_diff(yrs_a, np.array(rb["oof_y"]), np.array(rb["oof_proba"]), np.array(rp["oof_proba"]), np.array(rb["oof_ref"]), n_boot=n_boot)
                    summary["blocked_cv_era5_runoff"][k] = {
                        "n": int(len(yrs_a)),
                        "oni_only": strip_oof(ro),
                        "soil_only": strip_oof(rs),
                        "oni_plus_soil": strip_oof(rb),
                        "prob_persistence": strip_oof(rp),
                        "oni_soil_vs_oni": p_oni,
                        "oni_soil_vs_persistence": p_pers,
                    }
                    if reg == "detrended_xy":
                        ro_fdr_keys.append(k)
                        ro_soil_p1.append(rs["rpss"]["p_one_sided"])
                        ro_comb_p1.append(rb["rpss"]["p_one_sided"])
                        ro_comb_p2.append(rb["rpss"]["p_two_sided"])
                        ro_vsoni_p.append(p_oni["p_two_sided"])
                        ro_vspers_p.append(p_pers["p_two_sided"])
    qs1, qc1, qc2, qvo, qvp = bh_fdr(ro_soil_p1), bh_fdr(ro_comb_p1), bh_fdr(ro_comb_p2), bh_fdr(ro_vsoni_p), bh_fdr(ro_vspers_p)
    for k, a, b, c, d, e in zip(ro_fdr_keys, qs1, qc1, qc2, qvo, qvp):
        summary["blocked_cv_era5_runoff"][k]["bh_fdr_m48"] = {
            "soil_q_one": a, "oni_soil_q_one": b, "oni_soil_q_two": c, "vs_oni_q_two": d, "vs_pers_q_two": e
        }

    # C3 Boundary-Free Sensitivity Check (Sep-Oct vs SON for DJF; Mar-Apr vs MAM for JJA)
    so_swr = compute_window_map(era5_hydro["soil_root"], CUSTOM_WINDOWS["SO_prev"], 1980, 2025)
    so_sw4 = compute_window_map(era5_hydro["sw4_tva"], CUSTOM_WINDOWS["SO_prev"], 1980, 2025)
    son_swr = compute_window_map(era5_hydro["soil_root"], CUSTOM_WINDOWS["SON_prev"], 1980, 2025)
    son_sw4 = compute_window_map(era5_hydro["sw4_tva"], CUSTOM_WINDOWS["SON_prev"], 1980, 2025)
    ma_swr = compute_window_map(era5_hydro["soil_root"], CUSTOM_WINDOWS["MA_curr"], 1980, 2025)
    ma_sw4 = compute_window_map(era5_hydro["sw4_tva"], CUSTOM_WINDOWS["MA_curr"], 1980, 2025)
    mam_swr = compute_window_map(era5_hydro["soil_root"], CUSTOM_WINDOWS["MAM_curr"], 1980, 2025)
    mam_sw4 = compute_window_map(era5_hydro["sw4_tva"], CUSTOM_WINDOWS["MAM_curr"], 1980, 2025)

    for tag, seas, m_map, w_full, w_bf in [
        ("ERA5_DJF_ro_tot", "DJF", era5_hydro["ro_tot_mm_day"], (son_swr, son_sw4), (so_swr, so_sw4)),
        ("ERA5_DJF_ssro", "DJF", era5_hydro["ssro_mm_day"], (son_swr, son_sw4), (so_swr, so_sw4)),
        ("ERA5_JJA_ssro", "JJA", era5_hydro["ssro_mm_day"], (mam_swr, mam_sw4), (ma_swr, ma_sw4)),
        ("USGS_HCDN6_AW_DJF", "DJF", usgs_cols["r_hcdn6_aw_mm_day"], (son_swr, son_sw4), (so_swr, so_sw4)),
        ("USGS_3Gauge_AW_DJF", "DJF", usgs_cols["r_3gauge_aw_mm_day"], (son_swr, son_sw4), (so_swr, so_sw4)),
        ("USGS_HCDN6_AW_JJA", "JJA", usgs_cols["r_hcdn6_aw_mm_day"], (mam_swr, mam_sw4), (ma_swr, ma_sw4)),
    ]:
        ym = compute_seasonal_map(m_map, seas, 1983, 2024)
        yrs = sorted(y for y in ym if y in w_full[0] and y in w_bf[0])
        ya = np.asarray(yrs, dtype=np.int64)
        yv = np.asarray([ym[y] for y in yrs])
        xf = np.asarray([[w_full[0][y], w_full[1][y]] for y in yrs])
        xb = np.asarray([[w_bf[0][y], w_bf[1][y]] for y in yrs])
        rf = evaluate_blocked_cv_v2(ya, xf, yv, regime="detrended_xy", model_kind="ordinal", n_boot=n_boot, include_rev=False)
        rb = evaluate_blocked_cv_v2(ya, xb, yv, regime="detrended_xy", model_kind="ordinal", n_boot=n_boot, include_rev=False)
        summary["c3_boundary_free_sensitivity"][tag] = {
            "n": len(yrs),
            "full_3mo_soil_rpss": rf["rpss"],
            "boundary_free_2mo_soil_rpss": rb["rpss"],
        }

    print(f"[{time.time()-t0:5.1f}s] Completed ERA5 runoff CV + BH-FDR + C3 boundary-free sensitivity.")

    # =========================================================================
    # E. CFSv2 Diagnostics & Issue-Date-Matched Evaluation (C7)
    # =========================================================================
    for t_seas, cfs_map, lead_lbl in [("DJF", cfsv2_djf, "L1"), ("MAM", cfsv2_mam, "L2")]:
        summary["cfsv2_diagnostics_c7"][f"{t_seas}_{lead_lbl}"] = {}
        for ds_name, cols in [("ERA5", era5_exact), ("Daymet", daymet_cols)]:
            y_ser = compute_seasonal_map(cols["tp_mm_day"], t_seas, 1983, 2023)
            common = sorted(y for y in set(y_ser) & set(cfs_map) if (y - 1, "JAS") in oni_cpc and (y - 1, "SON") in oni_cpc)
            ya = np.asarray(common, dtype=np.int64)
            yv = np.asarray([y_ser[y] for y in common])
            xc = np.asarray([[cfs_map[y]] for y in common])
            x_jas = np.asarray([[oni_cpc[(y - 1, "JAS")]] for y in common])
            x_son = np.asarray([[oni_cpc[(y - 1, "SON")]] for y in common])

            # Regime discontinuity 1983-2011 vs 2012-2023 + wrong-sign ENSO teleconnection!
            m_pre = ya <= 2011
            m_post = ya >= 2012
            diag_blk = {
                "n": len(common),
                "year_range": [int(ya[0]), int(ya[-1])],
                "r_cfsv2_vs_obs": bootstrap_corr_ci(ya, xc[:, 0], yv, n_boot=n_boot),
                "r_cfsv2_vs_son_oni": bootstrap_corr_ci(ya, xc[:, 0], x_son[:, 0], n_boot=n_boot),
                "r_obs_vs_son_oni": bootstrap_corr_ci(ya, yv, x_son[:, 0], n_boot=n_boot),
                "pre_2011_mean_anom": round(float(np.mean(xc[m_pre, 0])), 4),
                "pre_2011_r_obs": round(float(np.corrcoef(xc[m_pre, 0], yv[m_pre])[0, 1]), 4),
                "post_2012_mean_anom": round(float(np.mean(xc[m_post, 0])), 4),
                "post_2012_r_obs": round(float(np.corrcoef(xc[m_post, 0], yv[m_post])[0, 1]), 4),
            }
            for reg in ("frozen", "detrended_y"):
                c_cfs = evaluate_blocked_cv_v2(ya, xc, yv, regime=reg, model_kind="emos", n_boot=n_boot, include_rev=(t_seas == "DJF"))
                c_jas = evaluate_blocked_cv_v2(ya, x_jas, yv, regime="frozen" if reg == "frozen" else "detrended_xy", model_kind="ordinal", n_boot=n_boot, include_rev=False)
                c_son = evaluate_blocked_cv_v2(ya, x_son, yv, regime="frozen" if reg == "frozen" else "detrended_xy", model_kind="ordinal", n_boot=n_boot, include_rev=False)
                oy, oref = np.array(c_cfs["oof_y"]), np.array(c_cfs["oof_ref"])
                diag_blk[reg] = {
                    "cfsv2_emos": strip_oof(c_cfs),
                    "jas_oni_oct1_matched": strip_oof(c_jas),
                    "son_oni_dec1": strip_oof(c_son),
                    "cfsv2_vs_jas_oct1": paired_bootstrap_diff(ya, oy, np.array(c_cfs["oof_proba"]), np.array(c_jas["oof_proba"]), oref, n_boot=n_boot),
                    "cfsv2_vs_son_dec1": paired_bootstrap_diff(ya, oy, np.array(c_cfs["oof_proba"]), np.array(c_son["oof_proba"]), oref, n_boot=n_boot),
                }
            summary["cfsv2_diagnostics_c7"][f"{t_seas}_{lead_lbl}"][ds_name] = diag_blk

    print(f"[{time.time()-t0:5.1f}s] Completed CFSv2 diagnostics & issue-date-matched benchmarks.")

    # =========================================================================
    # F. E3SMv3 S2S2D Upgraded Dual Assessment (C6, C7, C8)
    # =========================================================================
    summary["e3sm_s2s2d"] = evaluate_e3sm_v2(
        E3SM_CSV, era5_exact, era5_hydro, usgs_cols, oni_cpc, cfsv2_djf, n_boot=n_boot
    )
    print(f"[{time.time()-t0:5.1f}s] Completed E3SMv3 S2S2D v2 assessment (M_i EMOS, Weigel/Ferro, partial-r, Gulf SST, H2H).")

    # =========================================================================
    # G. Comprehensive 8-Gauge USGS Independent Validation (C2, C4, C5, C9)
    # =========================================================================
    usgs_payload: dict[str, Any] = {
        "sites": USGS_SITES,
        "coverage_geometry": {
            "tva_watershed_sqmi": 40900.0,
            "orig_3gauge_sqmi": 3779.0,
            "orig_3gauge_pct_tva": round(100.0 * 3779.0 / 40900.0, 2),
            "hcdn6_core_sqmi": 3430.0,
            "hcdn6_core_pct_tva": round(100.0 * 3430.0 / 40900.0, 2),
            "all8_total_sqmi": 5690.0,
            "all8_total_pct_tva": round(100.0 * 5690.0 / 40900.0, 2),
        },
        "inter_gauge_correlations": {},
        "seasonal_cv": {},
        "prospective_2009_2023_drift_audit": {},
        "djf_1997_retention_sensitivity": {},
        "extreme_tails_and_compound_jja_c9": {},
        "e3sm_vs_usgs_expanded": {},
    }

    # Inter-gauge DJF & JJA correlation matrix (C4)
    for seas in ("DJF", "JJA"):
        mat = {}
        smaps = {s["short"]: compute_seasonal_map(usgs_cols[f"r_{s['id']}_mm_day"], seas, 1983, 2024) for s in USGS_SITES}
        for s1 in USGS_SITES:
            k1 = s1["short"]
            mat[k1] = {}
            for s2 in USGS_SITES:
                k2 = s2["short"]
                cy = sorted(set(smaps[k1]) & set(smaps[k2]))
                mat[k1][k2] = round(float(np.corrcoef([smaps[k1][y] for y in cy], [smaps[k2][y] for y in cy])[0, 1]), 3)
        usgs_payload["inter_gauge_correlations"][seas] = mat

    # All 8 individual gauges + 6 composites across ALL 4 seasons
    all_usgs_targets = [(s["short"], f"r_{s['id']}_mm_day", True) for s in USGS_SITES] + [
        ("Comp_3Gauge_Eq", "r_3gauge_eq_mm_day", False),
        ("Comp_3Gauge_AW", "r_3gauge_aw_mm_day", False),
        ("Comp_HCDN6_AW", "r_hcdn6_aw_mm_day", False),
        ("Comp_HCDN6_Eq", "r_hcdn6_eq_mm_day", False),
        ("Comp_All8_Avail_AW", "r_all8_avail_aw_mm_day", False),
        ("Subbasin_East_AW", "r_east_aw_mm_day", False),
        ("Subbasin_CentralWest_AW", "r_central_west_aw_mm_day", False),
    ]

    # Collect p-values for BH-FDR across individual gauges (m=32: 8 gauges x 4 seasons; and orig 3 gauges m=12)
    fdr32_keys, fdr32_os_p1, fdr32_os_p2, fdr32_oq_p1, fdr32_oq_p2, fdr32_soil_p1, fdr32_pers_p1 = [], [], [], [], [], [], []
    orig3_shorts = {"Clinch_03528000", "FrenchBroad_03455000", "Buffalo_03604000"}
    fdr12_keys, fdr12_os_p1, fdr12_os_p2, fdr12_oq_p1, fdr12_oq_p2 = [], [], [], [], []

    for g_name, g_col, is_indiv in all_usgs_targets:
        usgs_payload["seasonal_cv"][g_name] = {}
        for seas in SEASONS:
            y_map = compute_seasonal_map(usgs_cols[g_col], seas, 1981, 2024)
            e5_map = compute_seasonal_map(era5_hydro["ro_tot_mm_day"], seas, 1981, 2024)
            _, iss_seas = shift_season(seas, 2000, 1)
            sr_map = sw_root_cache[iss_seas]
            sw4_m = sw4_cache[iss_seas]
            ql_map = compute_seasonal_map(usgs_cols[g_col], iss_seas, 1980, 2024)

            rows_g = []
            for yr in range(1983, 2025):
                iy, is_s = shift_season(seas, yr, 1)
                if yr in y_map and yr in e5_map and (iy, is_s) in oni_cpc and iy in sr_map and iy in sw4_m and iy in ql_map:
                    rows_g.append((yr, y_map[yr], e5_map[yr], oni_cpc[(iy, is_s)], sr_map[iy], sw4_m[iy], ql_map[iy]))
            yrs = np.asarray([r[0] for r in rows_g], dtype=np.int64)
            yv = np.asarray([r[1] for r in rows_g], dtype=np.float64)
            e5v = np.asarray([r[2] for r in rows_g], dtype=np.float64)
            x_oni = np.asarray([[r[3]] for r in rows_g])
            x_sw23 = np.asarray([[r[4]] for r in rows_g])
            x_sw4 = np.asarray([[r[5]] for r in rows_g])
            x_soil = np.asarray([[r[4], r[5]] for r in rows_g])
            x_os = np.asarray([[r[3], r[4], r[5]] for r in rows_g])
            x_q = np.asarray([[r[6]] for r in rows_g])
            x_oq = np.asarray([[r[3], r[6]] for r in rows_g])
            x_oqs = np.asarray([[r[3], r[6], r[4], r[5]] for r in rows_g])

            corr_e5 = bootstrap_corr_ci(yrs, yv, e5v, n_boot=n_boot)
            inc_rev = (seas in ("DJF", "JJA") and (not is_indiv or g_name in orig3_shorts or g_name == "Emory_03540500"))

            for reg in ("frozen", "detrended_xy", "causal_expanding_frozen", "causal_expanding_detxy"):
                if reg in ("frozen", "detrended_xy"):
                    r_oni = evaluate_blocked_cv_v2(yrs, x_oni, yv, regime=reg, model_kind="ordinal", n_boot=n_boot, include_rev=False)
                    r_sw23 = evaluate_blocked_cv_v2(yrs, x_sw23, yv, regime=reg, model_kind="ordinal", n_boot=n_boot, include_rev=False)
                    r_sw4 = evaluate_blocked_cv_v2(yrs, x_sw4, yv, regime=reg, model_kind="ordinal", n_boot=n_boot, include_rev=False)
                    r_soil = evaluate_blocked_cv_v2(yrs, x_soil, yv, regime=reg, model_kind="ordinal", n_boot=n_boot, include_rev=inc_rev)
                    r_os = evaluate_blocked_cv_v2(yrs, x_os, yv, regime=reg, model_kind="ordinal", n_boot=n_boot, include_rev=inc_rev)
                    r_q = evaluate_blocked_cv_v2(yrs, x_q, yv, regime=reg, model_kind="ordinal", n_boot=n_boot, include_rev=inc_rev)
                    r_oq = evaluate_blocked_cv_v2(yrs, x_oq, yv, regime=reg, model_kind="ordinal", n_boot=n_boot, include_rev=inc_rev)
                    r_oqs = evaluate_blocked_cv_v2(yrs, x_oqs, yv, regime=reg, model_kind="ordinal", n_boot=n_boot, include_rev=False)
                    oy, oref, oyrs = np.array(r_os["oof_y"]), np.array(r_os["oof_ref"]), np.array(r_os["oof_years"])
                    cell = {
                        "n": int(len(yrs)),
                        "corr_with_era5_ro_tot": corr_e5,
                        "oni_only": strip_oof(r_oni),
                        "sw23_only": strip_oof(r_sw23),
                        "sw4_only": strip_oof(r_sw4),
                        "era5_soil_only": strip_oof(r_soil),
                        "oni_plus_soil": strip_oof(r_os),
                        "usgs_persistence": strip_oof(r_q),
                        "oni_plus_q": strip_oof(r_oq),
                        "oni_plus_q_plus_soil": strip_oof(r_oqs),
                        "p_os_vs_oni": paired_bootstrap_diff(oyrs, oy, np.array(r_os["oof_proba"]), np.array(r_oni["oof_proba"]), oref, n_boot=n_boot),
                        "p_os_vs_soil": paired_bootstrap_diff(oyrs, oy, np.array(r_os["oof_proba"]), np.array(r_soil["oof_proba"]), oref, n_boot=n_boot),
                        "p_os_vs_oq": paired_bootstrap_diff(oyrs, oy, np.array(r_os["oof_proba"]), np.array(r_oq["oof_proba"]), oref, n_boot=n_boot),
                        "p_oqs_vs_oq": paired_bootstrap_diff(oyrs, oy, np.array(r_oqs["oof_proba"]), np.array(r_oq["oof_proba"]), oref, n_boot=n_boot),
                        "p_oq_vs_pers": paired_bootstrap_diff(oyrs, oy, np.array(r_oq["oof_proba"]), np.array(r_q["oof_proba"]), oref, n_boot=n_boot),
                    }
                    usgs_payload["seasonal_cv"][g_name][f"{seas}_{reg}"] = cell
                    if reg == "detrended_xy" and is_indiv:
                        fdr32_keys.append((g_name, f"{seas}_{reg}"))
                        fdr32_os_p1.append(r_os["rpss"]["p_one_sided"])
                        fdr32_os_p2.append(r_os["rpss"]["p_two_sided"])
                        fdr32_oq_p1.append(r_oq["rpss"]["p_one_sided"])
                        fdr32_oq_p2.append(r_oq["rpss"]["p_two_sided"])
                        fdr32_soil_p1.append(r_soil["rpss"]["p_one_sided"])
                        fdr32_pers_p1.append(r_q["rpss"]["p_one_sided"])
                        if g_name in orig3_shorts:
                            fdr12_keys.append((g_name, f"{seas}_{reg}"))
                            fdr12_os_p1.append(r_os["rpss"]["p_one_sided"])
                            fdr12_os_p2.append(r_os["rpss"]["p_two_sided"])
                            fdr12_oq_p1.append(r_oq["rpss"]["p_one_sided"])
                            fdr12_oq_p2.append(r_oq["rpss"]["p_two_sided"])
                else:
                    # Causal expanding CV (DJF & JJA for all targets to keep clean and fast)
                    if seas not in ("DJF", "JJA"):
                        continue
                    sub_reg = "frozen" if reg == "causal_expanding_frozen" else "detrended_xy"
                    e_os = evaluate_causal_expanding_cv(yrs, x_os, yv, regime=sub_reg, model_kind="ordinal", n_boot=n_boot)
                    e_oq = evaluate_causal_expanding_cv(yrs, x_oq, yv, regime=sub_reg, model_kind="ordinal", n_boot=n_boot)
                    e_q = evaluate_causal_expanding_cv(yrs, x_q, yv, regime=sub_reg, model_kind="ordinal", n_boot=n_boot)
                    usgs_payload["seasonal_cv"][g_name][f"{seas}_{reg}"] = {
                        "n_test": e_os["n"],
                        "oni_plus_soil": strip_oof(e_os),
                        "oni_plus_q": strip_oof(e_oq),
                        "usgs_persistence": strip_oof(e_q),
                    }

    # Attach BH-FDR q-values to USGS individual gauges
    for (gn, sk), a, b, c, d, e, f in zip(
        fdr32_keys, bh_fdr(fdr32_os_p1), bh_fdr(fdr32_os_p2), bh_fdr(fdr32_oq_p1), bh_fdr(fdr32_oq_p2), bh_fdr(fdr32_soil_p1), bh_fdr(fdr32_pers_p1)
    ):
        usgs_payload["seasonal_cv"][gn][sk]["bh_fdr_m32"] = {
            "oni_soil_q_one": a, "oni_soil_q_two": b, "oni_q_q_one": c, "oni_q_q_two": d, "soil_q_one": e, "pers_q_one": f
        }
    for (gn, sk), a, b, c, d in zip(
        fdr12_keys, bh_fdr(fdr12_os_p1), bh_fdr(fdr12_os_p2), bh_fdr(fdr12_oq_p1), bh_fdr(fdr12_oq_p2)
    ):
        usgs_payload["seasonal_cv"][gn][sk]["bh_fdr_orig3_m12"] = {
            "oni_soil_q_one": a, "oni_soil_q_two": b, "oni_q_q_one": c, "oni_q_q_two": d
        }

    # Prospective 2009-2023 Holdout Drift Audit on Key USGS DJF Targets (C2!)
    for g_name, g_col in [
        ("Clinch_03528000", "r_03528000_mm_day"),
        ("FrenchBroad_03455000", "r_03455000_mm_day"),
        ("Buffalo_03604000", "r_03604000_mm_day"),
        ("Emory_03540500", "r_03540500_mm_day"),
        ("Comp_3Gauge_AW", "r_3gauge_aw_mm_day"),
        ("Comp_HCDN6_AW", "r_hcdn6_aw_mm_day"),
        ("Comp_All8_Avail_AW", "r_all8_avail_aw_mm_day"),
    ]:
        ym = compute_seasonal_map(usgs_cols[g_col], "DJF", 1983, 2023)
        qm = compute_seasonal_map(usgs_cols[g_col], "SON", 1982, 2023)
        srm, sw4m = sw_root_cache["SON"], sw4_cache["SON"]
        cy = sorted(y for y in ym if (y - 1, "SON") in oni_cpc and (y - 1) in srm and (y - 1) in sw4m and (y - 1) in qm)
        ya = np.asarray(cy, dtype=np.int64)
        yv = np.asarray([ym[y] for y in cy])
        x_os = np.asarray([[oni_cpc[(y - 1, "SON")], srm[y - 1], sw4m[y - 1]] for y in cy])
        x_oq = np.asarray([[oni_cpc[(y - 1, "SON")], qm[y - 1]] for y in cy])
        x_q = np.asarray([[qm[y - 1]] for y in cy])

        pblk = {}
        for plbl, Xm in [("oni_plus_era5_soil", x_os), ("oni_plus_lagged_q", x_oq), ("usgs_persistence", x_q)]:
            pblk[plbl] = {
                "frozen_1983_2007": evaluate_prospective_normal_regime(ya, Xm, yv, normal_mode="frozen", model_mode="frozen", model_kind="ordinal", purge_years=1, n_boot=n_boot),
                "rolling_25yr_causal": evaluate_prospective_normal_regime(ya, Xm, yv, normal_mode="rolling", model_mode="rolling", model_kind="ordinal", window_years=25, purge_years=1, n_boot=n_boot),
                "expanding_linear_causal": evaluate_prospective_normal_regime(ya, Xm, yv, normal_mode="expanding_linear", model_mode="expanding", model_kind="ordinal", purge_years=1, n_boot=n_boot),
            }
        usgs_payload["prospective_2009_2023_drift_audit"][g_name] = pblk

    # C4: DJF 1997 Retention Sensitivity (N=39 vs N=40 vs N=42)
    for cname, col in [("Comp_3Gauge_Eq", "r_3gauge_eq_mm_day"), ("Comp_3Gauge_AW", "r_3gauge_aw_mm_day"), ("Comp_3Gauge_Avail_AW", "r_3gauge_avail_aw_mm_day")]:
        ym = compute_seasonal_map(usgs_cols[col], "DJF", 1983, 2024)
        cy = sorted(y for y in ym if (y - 1, "SON") in oni_cpc and (y - 1) in sw_root_cache["SON"] and (y - 1) in sw4_cache["SON"])
        ya = np.asarray(cy, dtype=np.int64)
        yv = np.asarray([ym[y] for y in cy])
        x_os = np.asarray([[oni_cpc[(y - 1, "SON")], sw_root_cache["SON"][y - 1], sw4_cache["SON"][y - 1]] for y in cy])
        usgs_payload["djf_1997_retention_sensitivity"][cname] = {
            "n": len(cy),
            "includes_1997": 1997 in cy,
            "detrended_xy_rpss": evaluate_blocked_cv_v2(ya, x_os, yv, regime="detrended_xy", model_kind="ordinal", n_boot=n_boot, include_rev=False)["rpss"],
            "frozen_rpss": evaluate_blocked_cv_v2(ya, x_os, yv, regime="frozen", model_kind="ordinal", n_boot=n_boot, include_rev=False)["rpss"],
        }

    # C5: Block-Length (L=1..5) and Fold-Count (K=4..7) Sensitivity Checks on Flagship Targets
    s_h6 = compute_seasonal_map(usgs_cols["r_hcdn6_aw_mm_day"], "DJF", 1983, 2024)
    q_h6 = compute_seasonal_map(usgs_cols["r_hcdn6_aw_mm_day"], "SON", 1982, 2024)
    cy6 = sorted(y for y in s_h6 if (y - 1, "SON") in oni_cpc and (y - 1) in q_h6 and (y - 1) in sw_root_cache["SON"])
    ya6 = np.asarray(cy6, dtype=np.int64)
    yv6 = np.asarray([s_h6[y] for y in cy6])
    x6_oq = np.asarray([[oni_cpc[(y - 1, "SON")], q_h6[y - 1]] for y in cy6])
    x6_os = np.asarray([[oni_cpc[(y - 1, "SON")], sw_root_cache["SON"][y - 1], sw4_cache["SON"][y - 1]] for y in cy6])

    L_sens, K_sens = {}, {}
    for L in (1, 2, 3, 4, 5):
        L_sens[f"L{L}"] = {
            "HCDN6_AW_DJF_ONI_Q": evaluate_blocked_cv_v2(ya6, x6_oq, yv6, regime="detrended_xy", model_kind="ordinal", block_len=L, n_boot=n_boot, include_rev=False)["rpss"],
            "HCDN6_AW_DJF_ONI_Soil": evaluate_blocked_cv_v2(ya6, x6_os, yv6, regime="detrended_xy", model_kind="ordinal", block_len=L, n_boot=n_boot, include_rev=False)["rpss"],
        }
    for K in (4, 5, 6, 7):
        K_sens[f"K{K}"] = {
            "HCDN6_AW_DJF_ONI_Q": evaluate_blocked_cv_v2(ya6, x6_oq, yv6, regime="detrended_xy", model_kind="ordinal", n_folds=K, n_boot=n_boot, include_rev=False)["rpss"],
            "HCDN6_AW_DJF_ONI_Soil": evaluate_blocked_cv_v2(ya6, x6_os, yv6, regime="detrended_xy", model_kind="ordinal", n_folds=K, n_boot=n_boot, include_rev=False)["rpss"],
        }
    summary["c5_bootstrap_and_kfold_sensitivity"] = {"block_len_L1_to_L5": L_sens, "kfold_K4_to_K7": K_sens}

    # C9: Extreme-Tail (Q20 Low-Flow / Q80 High-Flow) & Compound JJA (Low-Q AND High-T) Diagnostics
    def _eval_binary_tail(yrs: np.ndarray, X: np.ndarray, y_val: np.ndarray, thresh_q: float, tail: str, regime: str = "detrended_xy") -> dict[str, Any]:
        """Binary extreme-tail verification using fold-internal threshold & purged L2 binary logistic."""
        n = len(yrs)
        folds = np.array_split(np.arange(n), 5)
        oof_y = np.zeros(n, dtype=np.float64)
        oof_p = np.zeros(n, dtype=np.float64)
        p_ref = thresh_q / 100.0 if tail == "low" else (1.0 - thresh_q / 100.0)
        for te_idx in folds:
            te_m = np.zeros(n, dtype=bool)
            te_m[te_idx] = True
            tr_m = (yrs < yrs[te_idx[0]] - 1) | (yrs > yrs[te_idx[-1]] + 1)
            X_adj, y_anom, _, _ = make_fold_labels_and_X(yrs, X, y_val, tr_m, regime=regime)
            thr = float(np.percentile(y_anom[tr_m], thresh_q))
            yb = (y_anom <= thr).astype(np.float64) if tail == "low" else (y_anom >= thr).astype(np.float64)
            # Binary L2 logistic (C=0.5)
            mu = np.mean(X_adj[tr_m], axis=0, keepdims=True)
            sd = np.where(np.std(X_adj[tr_m], axis=0, keepdims=True) < 1e-8, 1.0, np.std(X_adj[tr_m], axis=0, keepdims=True))
            Xt, Xs = (X_adj[tr_m] - mu) / sd, (X_adj[te_m] - mu) / sd
            d = Xt.shape[1]
            def fg(par):
                w, b = par[:d], par[d]
                pr = _sigmoid(Xt @ w + b)
                nll = -float(np.sum(yb[tr_m] * np.log(np.clip(pr, 1e-12, 1.0)) + (1 - yb[tr_m]) * np.log(np.clip(1 - pr, 1e-12, 1.0))))
                reg_v = 0.5 * 2.0 * float(np.dot(w, w))
                df = pr - yb[tr_m]
                return nll + reg_v, np.concatenate([Xt.T @ df + 2.0 * w, [float(np.sum(df))]])
            res = minimize(fg, np.zeros(d + 1), jac=True, method="L-BFGS-B")
            oof_y[te_m] = yb[te_m]
            oof_p[te_m] = _sigmoid(Xs @ res.x[:d] + res.x[d])
        rng_t = np.random.default_rng(2045)
        idx = gap_respecting_block_indices(yrs, 2, n_boot, rng_t)
        bsf = (oof_p - oof_y) ** 2
        bsr = (p_ref - oof_y) ** 2
        pt = 1.0 - float(np.mean(bsf)) / float(np.mean(bsr))
        ss = 1.0 - np.mean(bsf[idx], axis=1) / np.mean(bsr[idx], axis=1)
        lo, hi = np.percentile(ss, [2.5, 97.5])
        rev = cost_loss_rev_bootstrapped(oof_y, oof_p, idx)
        return {"n": n, "base_rate_obs": round(float(np.mean(oof_y)), 3), "bss": round(pt, 4), "bss_ci": [round(float(lo), 4), round(float(hi), 4)], "sig_pos_95": bool(lo > 0.0), "rev_max": rev["rev_max"], "rev_max_ci": rev["rev_max_ci"], "integrated_pos_rev": rev["integrated_pos_rev"]}

    # DJF Q20 dry extreme & Q80 flood extreme on HCDN-6 AW
    usgs_payload["extreme_tails_and_compound_jja_c9"]["DJF_HCDN6_Q20_low_ONI_Q"] = _eval_binary_tail(ya6, x6_oq, yv6, 20.0, "low")
    usgs_payload["extreme_tails_and_compound_jja_c9"]["DJF_HCDN6_Q80_high_ONI_Q"] = _eval_binary_tail(ya6, x6_oq, yv6, 80.0, "high")
    usgs_payload["extreme_tails_and_compound_jja_c9"]["DJF_HCDN6_Q20_low_ONI_Soil"] = _eval_binary_tail(ya6, x6_os, yv6, 20.0, "low")
    usgs_payload["extreme_tails_and_compound_jja_c9"]["DJF_HCDN6_Q80_high_ONI_Soil"] = _eval_binary_tail(ya6, x6_os, yv6, 80.0, "high")

    # Compound JJA Thermal Compliance Stress: (HCDN-6 JJA Q <= Q33) AND (Daymet JJA T2m >= Q67)
    jja_q = compute_seasonal_map(usgs_cols["r_hcdn6_aw_mm_day"], "JJA", 1983, 2024)
    mam_q = compute_seasonal_map(usgs_cols["r_hcdn6_aw_mm_day"], "MAM", 1983, 2024)
    jja_t = compute_seasonal_map(daymet_cols["t2m_C"], "JJA", 1983, 2024)
    cj_yrs = sorted(set(jja_q) & set(mam_q) & set(jja_t))
    ya_j = np.asarray(cj_yrs, dtype=np.int64)
    qv_j = np.asarray([jja_q[y] for y in cj_yrs])
    tv_j = np.asarray([jja_t[y] for y in cj_yrs])
    mq_j = np.asarray([[mam_q[y]] for y in cj_yrs])
    # Evaluate compound event under frozen (includes secular warming!) vs detrended
    for reg_lbl, use_det in [("frozen_with_warming", False), ("detrended_interannual", True)]:
        n = len(ya_j)
        folds = np.array_split(np.arange(n), 5)
        oy_c, op_c, oref_c = np.zeros(n), np.zeros(n), np.zeros(n)
        for te_idx in folds:
            te_m = np.zeros(n, dtype=bool); te_m[te_idx] = True
            tr_m = (ya_j < ya_j[te_idx[0]] - 1) | (ya_j > ya_j[te_idx[-1]] + 1)
            if use_det:
                sq, iq = np.polyfit(ya_j[tr_m].astype(float), qv_j[tr_m], 1)
                st, it = np.polyfit(ya_j[tr_m].astype(float), tv_j[tr_m], 1)
                qa = qv_j - (sq * ya_j + iq)
                ta = tv_j - (st * ya_j + it)
            else:
                qa, ta = qv_j.copy(), tv_j.copy()
            q33 = float(np.percentile(qa[tr_m], 100 / 3))
            t67 = float(np.percentile(ta[tr_m], 200 / 3))
            yc = ((qa <= q33) & (ta >= t67)).astype(np.float64)
            base_c = float(np.mean(yc[tr_m]))
            mu, sd = float(np.mean(mq_j[tr_m])), max(float(np.std(mq_j[tr_m])), 1e-8)
            Xt, Xs = (mq_j[tr_m] - mu) / sd, (mq_j[te_m] - mu) / sd
            def fg(par):
                w, b = par[0], par[1]
                pr = _sigmoid(Xt[:, 0] * w + b)
                nll = -float(np.sum(yc[tr_m] * np.log(np.clip(pr, 1e-12, 1.0)) + (1 - yc[tr_m]) * np.log(np.clip(1 - pr, 1e-12, 1.0))))
                df = pr - yc[tr_m]
                return nll + w * w, np.array([float(np.dot(Xt[:, 0], df)) + 2.0 * w, float(np.sum(df))])
            res = minimize(fg, np.array([0.0, 0.0]), jac=True, method="L-BFGS-B")
            oy_c[te_m] = yc[te_m]
            op_c[te_m] = _sigmoid(Xs[:, 0] * res.x[0] + res.x[1])
            oref_c[te_m] = base_c
        rng_c = np.random.default_rng(2047)
        idx = gap_respecting_block_indices(ya_j, 2, n_boot, rng_c)
        bsf, bsr = (op_c - oy_c) ** 2, (oref_c - oy_c) ** 2
        pt = 1.0 - float(np.mean(bsf)) / float(np.mean(bsr))
        ss = 1.0 - np.mean(bsf[idx], axis=1) / np.mean(bsr[idx], axis=1)
        lo, hi = np.percentile(ss, [2.5, 97.5])
        usgs_payload["extreme_tails_and_compound_jja_c9"][f"JJA_compound_lowQ_highT_{reg_lbl}"] = {
            "n": n,
            "n_compound_events": int(np.sum(oy_c)),
            "event_rate": round(float(np.mean(oy_c)), 3),
            "bss_from_spring_Q": round(pt, 4),
            "bss_ci": [round(float(lo), 4), round(float(hi), 4)],
            "sig_pos_95": bool(lo > 0.0),
        }

    # Direct E3SMv3 QRUNOFF vs Expanded USGS Composites (M_i/Spread-Aware EMOS + Fair RPSS!)
    e3sm_rows = []
    with E3SM_CSV.open("r", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r.get("status", "ok") == "ok":
                e3sm_rows.append(r)
    by_im_e = {(int(r["init_month"]), int(r["init_year"]), r["member"], int(r["lead_month"])): r for r in e3sm_rows}
    all_mems = [f"EN{k:02d}" for k in range(10)]

    for cname, gcol in [
        ("Comp_HCDN6_AW", "r_hcdn6_aw_mm_day"),
        ("Comp_All8_Avail_AW", "r_all8_avail_aw_mm_day"),
        ("Comp_3Gauge_AW", "r_3gauge_aw_mm_day"),
        ("Comp_3Gauge_Eq", "r_3gauge_eq_mm_day"),
    ]:
        usgs_payload["e3sm_vs_usgs_expanded"][cname] = {}
        for lbl, im, t_seas, lmonths, yoff in [
            ("Nov_DJF_L1", 11, "DJF", (2, 3, 4), 1),
            ("May_DJF_L3", 5, "DJF", (8, 9, 10), 1),
            ("May_JJA_L1", 5, "JJA", (2, 3, 4), 0),
        ]:
            obs_m = compute_seasonal_map(usgs_cols[gcol], t_seas, 1980, 2024)
            by_ty: dict[int, list[float]] = defaultdict(list)
            for iy in range(1980, 2019):
                ty = iy + yoff
                if ty not in obs_m:
                    continue
                for mem in all_mems:
                    vs = [by_im_e.get((im, iy, mem, lm), {}).get("qrunoff_mm_day", "") for lm in lmonths]
                    if all(x != "" for x in vs):
                        by_ty[ty].append(float(np.mean([float(x) for x in vs])))
            valid_ty = sorted(ty for ty, ms in by_ty.items() if len(ms) >= 3)
            ya = np.asarray(valid_ty, dtype=np.int64)
            yo = np.asarray([obs_m[y] for y in valid_ty])
            xf = np.asarray([[float(np.mean(by_ty[y]))] for y in valid_ty])
            ma = np.asarray([len(by_ty[y]) for y in valid_ty], dtype=float)
            s2a = np.asarray([float(np.var(by_ty[y], ddof=1)) for y in valid_ty], dtype=float)
            usgs_payload["e3sm_vs_usgs_expanded"][cname][lbl] = {
                "n": int(len(ya)),
                "year_range": [int(ya[0]), int(ya[-1])],
                "corr_raw": bootstrap_corr_ci(ya, xf[:, 0], yo, n_boot=n_boot),
                "frozen_emos_hetero": strip_oof(evaluate_blocked_cv_v2(ya, xf, yo, regime="frozen", model_kind="emos", n_boot=n_boot, M_arr=ma, S2_arr=s2a)),
                "detrended_emos_hetero": strip_oof(evaluate_blocked_cv_v2(ya, xf, yo, regime="detrended_y", model_kind="emos", n_boot=n_boot, M_arr=ma, S2_arr=s2a)),
                "detrended_emos_homo": strip_oof(evaluate_blocked_cv_v2(ya, xf, yo, regime="detrended_y", model_kind="emos", n_boot=n_boot, include_rev=False)),
            }

    # Write both JSONs
    p_main = OUT_DIR / "v2_verification_summary.json"
    p_usgs = OUT_DIR / "v2_usgs_validation.json"
    p_main.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    p_usgs.write_text(json.dumps(usgs_payload, indent=2) + "\n", encoding="utf-8")
    print(f"[{time.time()-t0:5.1f}s] Wrote {p_main} ({p_main.stat().st_size/1e3:.1f} KB) and {p_usgs} ({p_usgs.stat().st_size/1e3:.1f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
