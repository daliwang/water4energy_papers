#!/usr/bin/env python3
"""
Option A (*Climate Services*) — Complete Seasonal-to-Annual (1-4 Seasons / 3-12 Months
+ Year-1+ E3SM S2S2D) Probabilistic Verification Engine.

100% Local Mac CPU, pure numpy + scipy + stdlib (zero pandas/sklearn/netCDF4 required;
reads CFSv2 NetCDF-3 Classic files natively via scipy.io.netcdf_file).

Full verification suite:
  A. Non-stationarity audit (1983-2007 vs 2009-2023 shifts, 1983-2024 linear trends,
     frozen tercile counts) across ERA5 (T2m, Precip, ro_tot, ssro, sro) and Daymet V4 1-km.
  B. Three-regime operational tercile comparison:
     1) Frozen early baseline (1983-2007 / fold-mean),
     2) Fold-internal linearly detrended anomalies,
     3) Operational causal trailing rolling climatology (WMO/NOAA style, trailing 25-yr).
  C. Contemporaneous DJF NAO -> DJF Temp paradox diagnosis (ERA5 & Daymet).
  D. All 4 seasons (DJF, MAM, JJA, SON) x Leads 1-4 seasons (3-12 months):
     - ERA5 & Daymet Precip and T2m (ONI, NAO, ONI+NAO, Antecedent Soil Moisture,
       Teleconnection+Soil, Probabilistic Lagged-Target Persistence).
     - ERA5 Runoff targets: ro_tot (total), ssro (subsurface), sro (surface),
       testing teleconnection vs. land-hydrology memory (sw23_tva + sw4_tva).
  E. Operational Probabilistic CFSv2 (Gaussian EMOS, zero-leakage) for Oct-init
     DJF (Lead-1) and MAM (Lead-2) precipitation (1983-2023, N=41) vs causal ONI Logistic.
  F. E3SMv3 S2S2D Dual Assessment (77 May/Nov cases 1980-2018, up to 10 members, 24 months):
     (1) Direct bias-corrected dynamical verification vs ERA5 across Leads 1-5 seasons
         for T2m, Precip, QRUNOFF (vs ro_tot), QOVER (vs sro), QDRAI (vs ssro) using BOTH
         empirical member-count probabilities and ensemble-mean Gaussian EMOS.
     (2) Matched-years head-to-head comparison (1983-2019): Causal ONI Logistic vs
         CFSv2-EMOS vs E3SMv3 S2S2D on DJF Precip (and E3SM vs Teleconnection+Soil on runoff).
     (3) Internal E3SM teleconnection fidelity & ENSO skill diagnostic:
         - E3SM Nino3.4 forecast skill vs ERA5 Nino3.4 across Leads 1-5 seasons,
         - Internal E3SM Nino3.4 -> E3SM TVA Precip/Runoff/T2m correlation & RPSS vs ERA5,
         - Observed ONI -> E3SM TVA response vs Observed ONI -> ERA5 TVA response.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
from scipy.io import netcdf_file
from scipy.optimize import minimize
from scipy.stats import norm

# ---------------------------------------------------------------------------
# Default paths
# ---------------------------------------------------------------------------
PAPER_ROOT = Path(__file__).resolve().parents[1]
STAGED_DIR = PAPER_ROOT / "data_staged"
W4E_DATA = Path("/Users/7xw/Documents/Work/Water4Energy/data")

ERA5_EXACT_CSV = STAGED_DIR / "tva_monthly_means_1980_2024.csv"
ERA5_HYDRO_CSV = STAGED_DIR / "era5_tva_monthly_hydro_1980_2025.csv"
DAYMET_CSV = STAGED_DIR / "tva_monthly_means_daymet_1980_2024.csv"
INDEX_CACHE = STAGED_DIR
CFSV2_RAW = W4E_DATA / "03_seasonal_products" / "cfsv2" / "raw"
E3SM_CSV = STAGED_DIR / "e3sm_s2s2d_tva_monthly_10mem.csv"

LAT_S, LAT_N = 34.0, 37.8
LON_W, LON_E = -90.5, -81.0

SEASONS = ("DJF", "MAM", "JJA", "SON")
SEASON_MONTHS = {
    "DJF": [(-1, 12), (0, 1), (0, 2)],
    "MAM": [(0, 3), (0, 4), (0, 5)],
    "JJA": [(0, 6), (0, 7), (0, 8)],
    "SON": [(0, 9), (0, 10), (0, 11)],
}
SEASON_TO_ONI_TOKEN = {"DJF": "DJF", "MAM": "MAM", "JJA": "JJA", "SON": "SON"}


# ===========================================================================
# 1. Core Probabilistic Verification Metrics & Circular Block Bootstrap
# ===========================================================================

def rps_score(y_true: np.ndarray, proba: np.ndarray) -> np.ndarray:
    n, k = proba.shape
    oh = np.zeros((n, k), dtype=np.float64)
    oh[np.arange(n), y_true] = 1.0
    cdf_p = np.cumsum(proba, axis=1)[:, :-1]
    cdf_o = np.cumsum(oh, axis=1)[:, :-1]
    return np.sum((cdf_p - cdf_o) ** 2, axis=1)


def rpss(y_true: np.ndarray, proba: np.ndarray, ref_proba: np.ndarray) -> float:
    s_f = float(np.mean(rps_score(y_true, proba)))
    s_r = float(np.mean(rps_score(y_true, ref_proba)))
    return float(1.0 - s_f / s_r) if s_r > 1e-12 else float("nan")


def brier_multi_per_sample(y_true: np.ndarray, proba: np.ndarray) -> np.ndarray:
    n, k = proba.shape
    oh = np.zeros((n, k), dtype=np.float64)
    oh[np.arange(n), y_true] = 1.0
    return np.sum((proba - oh) ** 2, axis=1)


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


def cost_loss_rev(
    y_bin: np.ndarray,
    p_bin: np.ndarray,
    cl_grid: np.ndarray | None = None,
) -> dict[str, Any]:
    if cl_grid is None:
        cl_grid = np.linspace(0.05, 0.95, 19)
    y = np.asarray(y_bin, dtype=np.float64)
    p = np.asarray(p_bin, dtype=np.float64)
    s = float(np.mean(y))
    revs = []
    for alpha in cl_grid:
        act = (p >= alpha).astype(np.float64)
        e_fcst = float(np.mean(alpha * act + (1.0 - act) * y))
        e_clim = min(alpha, s)
        e_perf = alpha * s
        denom = e_clim - e_perf
        val = (e_clim - e_fcst) / denom if denom > 1e-12 else float("nan")
        revs.append(float(val))
    arr = np.asarray(revs, dtype=np.float64)
    finite = np.isfinite(arr)
    return {
        "cl_grid": [round(float(x), 3) for x in cl_grid],
        "rev": [round(float(x), 4) if np.isfinite(x) else None for x in arr],
        "rev_max": round(float(np.nanmax(arr)), 4) if np.any(finite) else float("nan"),
        "rev_at_base_rate": round(float(arr[int(np.argmin(np.abs(cl_grid - s)))]), 4) if np.any(finite) else float("nan"),
        "positive_cl_fraction": round(float(np.mean(arr[finite] > 0.0)), 4) if np.any(finite) else 0.0,
    }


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


def circular_block_bootstrap_indices(n: int, block_len: int, n_boot: int, rng: np.random.Generator) -> np.ndarray:
    block_len = max(1, min(block_len, n))
    n_blocks = int(math.ceil(n / block_len))
    starts = rng.integers(0, n, size=(n_boot, n_blocks))
    offsets = np.arange(block_len)[None, None, :]
    idx = (starts[:, :, None] + offsets) % n
    return idx.reshape(n_boot, -1)[:, :n]


def bootstrap_skill_ci(
    y_true: np.ndarray,
    proba: np.ndarray,
    ref_proba: np.ndarray,
    *,
    block_len: int = 2,
    n_boot: int = 5000,
    seed: int = 2026,
) -> dict[str, Any]:
    n = len(y_true)
    rng = np.random.default_rng(seed)
    idx = circular_block_bootstrap_indices(n, block_len, n_boot, rng)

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
        return {
            "point": round(float(pt), 4),
            "ci_lo": round(float(lo), 4),
            "ci_hi": round(float(hi), 4),
            "p_gt0": round(p_gt0, 4),
            "sig_pos_95": bool(lo > 0.0),
        }

    pred = np.argmax(proba, axis=1)
    return {
        "n": int(n),
        "rpss": _boot_ss(rps_f, rps_r),
        "bss_multi": _boot_ss(bs_f, bs_r),
        "bss_low": _boot_ss(bs_lo_f, bs_lo_r),
        "bss_high": _boot_ss(bs_hi_f, bs_hi_r),
        "hit": round(float(np.mean(pred == y_true)), 4),
        "heidke": round(heidke_skill(y_true, pred), 4),
        "contingency": contingency_matrix(y_true, pred),
        "murphy_low": murphy_decomposition(y_low, proba[:, 0]),
        "murphy_high": murphy_decomposition(y_hi, proba[:, 2]),
        "rev_low": cost_loss_rev(y_low, proba[:, 0]),
        "rev_high": cost_loss_rev(y_hi, proba[:, 2]),
    }


def paired_bootstrap_diff(
    y_true: np.ndarray,
    proba_a: np.ndarray,
    proba_b: np.ndarray,
    ref_proba: np.ndarray,
    *,
    block_len: int = 2,
    n_boot: int = 5000,
    seed: int = 2027,
) -> dict[str, float]:
    n = len(y_true)
    rng = np.random.default_rng(seed)
    idx = circular_block_bootstrap_indices(n, block_len, n_boot, rng)

    rps_a = rps_score(y_true, proba_a)
    rps_b = rps_score(y_true, proba_b)
    rps_r = rps_score(y_true, ref_proba)
    d_rpss_pt = rpss(y_true, proba_a, ref_proba) - rpss(y_true, proba_b, ref_proba)
    mr = np.mean(rps_r[idx], axis=1)
    d_rpss = (np.mean(rps_b[idx], axis=1) - np.mean(rps_a[idx], axis=1)) / np.maximum(mr, 1e-12)
    lo, hi = np.percentile(d_rpss, [2.5, 97.5])
    p_two = float(2.0 * min(np.mean(d_rpss <= 0.0), np.mean(d_rpss >= 0.0)))
    return {
        "delta_rpss": round(float(d_rpss_pt), 4),
        "ci_lo": round(float(lo), 4),
        "ci_hi": round(float(hi), 4),
        "p_two_sided": round(min(1.0, p_two), 4),
    }


def bootstrap_corr_ci(x: np.ndarray, y: np.ndarray, block_len: int = 2, n_boot: int = 5000, seed: int = 2028) -> dict[str, Any]:
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    m = np.isfinite(x) & np.isfinite(y)
    x, y = x[m], y[m]
    n = len(x)
    if n < 5 or np.std(x) < 1e-12 or np.std(y) < 1e-12:
        return {"n": int(n), "r": float("nan"), "ci_lo": float("nan"), "ci_hi": float("nan"), "p_two_sided": 1.0}
    r0 = float(np.corrcoef(x, y)[0, 1])
    rng = np.random.default_rng(seed)
    idx = circular_block_bootstrap_indices(n, block_len, n_boot, rng)
    xb = x[idx] - np.mean(x[idx], axis=1, keepdims=True)
    yb = y[idx] - np.mean(y[idx], axis=1, keepdims=True)
    den = np.sqrt(np.sum(xb * xb, axis=1) * np.sum(yb * yb, axis=1))
    rb = np.where(den > 1e-12, np.sum(xb * yb, axis=1) / np.maximum(den, 1e-12), np.nan)
    rb = rb[np.isfinite(rb)]
    lo, hi = np.percentile(rb, [2.5, 97.5])
    p_two = float(2.0 * min(np.mean(rb <= 0.0), np.mean(rb >= 0.0)))
    return {
        "n": int(n),
        "r": round(r0, 4),
        "ci_lo": round(float(lo), 4),
        "ci_hi": round(float(hi), 4),
        "p_two_sided": round(min(1.0, p_two), 4),
    }


def strip_oof(d: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in d.items() if not k.startswith("oof_")}


# ===========================================================================
# 2. Pure-Stdlib/SciPy Data Parsers (Strict Causal Alignment)
# ===========================================================================

def parse_oni_cpc(path: Path) -> dict[tuple[int, str], float]:
    out: dict[tuple[int, str], float] = {}
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        parts = line.split()
        if len(parts) < 4:
            continue
        try:
            seas = parts[0].upper()
            yr = int(parts[1])
            anom = float(parts[3])
        except ValueError:
            continue
        if abs(anom) < 50.0:
            out[(yr, seas)] = anom
    return out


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


def load_monthly_target_csv(path: Path) -> dict[str, dict[tuple[int, int], float]]:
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


def compute_seasonal_map(
    monthly_map: dict[tuple[int, int], float],
    season: str,
    y0: int = 1981,
    y1: int = 2025,
) -> dict[int, float]:
    out: dict[int, float] = {}
    for yr in range(y0, y1 + 1):
        vals = []
        ok = True
        for dy, mm in SEASON_MONTHS[season]:
            key = (yr + dy, mm)
            if key not in monthly_map or not np.isfinite(monthly_map[key]):
                ok = False
                break
            vals.append(monthly_map[key])
        if ok:
            out[yr] = float(np.mean(vals))
    return out


def shift_season(target_season: str, target_year: int, lead_seasons: int) -> tuple[int, str]:
    idx_t = SEASONS.index(target_season)
    total = target_year * 4 + idx_t - lead_seasons
    return total // 4, SEASONS[total % 4]


def load_and_stage_cfsv2_oct(
    cfsv2_raw: Path,
    staged_csv: Path,
    y0: int = 1983,
    y1: int = 2024,
) -> dict[str, dict[int, float]]:
    """Load Oct-init CFSv2 precip anomalies for BOTH DJF (Lead-1, t=2..4) and MAM (Lead-2, t=5..7).

    Reads NetCDF-3 Classic directly via scipy.io.netcdf_file (zero netCDF4 required) and stages
    a compact reproducible CSV under data_staged/cfsv2_oct_tva_1982_2022.csv.
    """
    if staged_csv.exists():
        djf_map, mam_map = {}, {}
        with staged_csv.open("r", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                ty = int(r["target_year"])
                if y0 <= ty <= y1:
                    djf_map[ty] = float(r["djf_anom_mm_day"])
                    mam_map[ty] = float(r["mam_anom_mm_day"])
        return {"DJF": djf_map, "MAM": mam_map}

    clim_path = cfsv2_raw / "clim" / "CFSv2.prate.10.mon.clim.nc"
    oct_dir = cfsv2_raw / "nmme_ensmean_netcdf" / "oct2025ic"

    if clim_path.exists() and oct_dir.exists():
        def _tva_mean(field: np.ndarray, lat: np.ndarray, lon: np.ndarray) -> float:
            lat_m = (lat >= LAT_S) & (lat <= LAT_N)
            lo, hi = (LON_W % 360.0, LON_E % 360.0) if np.nanmax(lon) > 180.0 else (LON_W, LON_E)
            lon_m = (lon >= lo) & (lon <= hi)
            sub = field[np.ix_(lat_m, lon_m)]
            w = np.cos(np.deg2rad(lat[lat_m]))[:, None] * np.ones((1, int(lon_m.sum())))
            m = np.isfinite(sub) & (np.abs(sub) < 1e15)
            return float(np.average(sub[m], weights=w[m])) if np.any(m) else float("nan")

        with netcdf_file(str(clim_path), "r", mmap=False) as ds:
            lat = np.asarray(ds.variables["lat"][:], dtype=np.float64)
            lon = np.asarray(ds.variables["lon"][:], dtype=np.float64)
            clim = np.asarray(ds.variables["clim"][:], dtype=np.float64)
            clim_djf = float(np.mean([_tva_mean(clim[i], lat, lon) for i in (2, 3, 4)]))
            clim_mam = float(np.mean([_tva_mean(clim[i], lat, lon) for i in (5, 6, 7)]))

        djf_map: dict[int, float] = {}
        mam_map: dict[int, float] = {}
        rows_out = []
        for yr in range(y0, y1 + 1):
            fp = oct_dir / f"CFSv2.prate.{yr - 1}10.ENSMEAN.fcst.nc"
            if not fp.exists():
                continue
            with netcdf_file(str(fp), "r", mmap=False) as ds:
                lat = np.asarray(ds.variables["lat"][:], dtype=np.float64)
                lon = np.asarray(ds.variables["lon"][:], dtype=np.float64)
                fcst = np.asarray(ds.variables["fcst"][:], dtype=np.float64)
                raw_djf = float(np.mean([_tva_mean(fcst[i], lat, lon) * 86400.0 for i in (2, 3, 4)]))
                raw_mam = float(np.mean([_tva_mean(fcst[i], lat, lon) * 86400.0 for i in (5, 6, 7)]))
            anom_djf = raw_djf - clim_djf
            anom_mam = raw_mam - clim_mam
            djf_map[yr] = anom_djf
            mam_map[yr] = anom_mam
            rows_out.append({
                "init_year": yr - 1,
                "target_year": yr,
                "djf_raw_mm_day": f"{raw_djf:.5f}",
                "djf_anom_mm_day": f"{anom_djf:.5f}",
                "mam_raw_mm_day": f"{raw_mam:.5f}",
                "mam_anom_mm_day": f"{anom_mam:.5f}",
            })
        staged_csv.parent.mkdir(parents=True, exist_ok=True)
        with staged_csv.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=["init_year", "target_year", "djf_raw_mm_day", "djf_anom_mm_day", "mam_raw_mm_day", "mam_anom_mm_day"])
            w.writeheader()
            w.writerows(rows_out)
        return {"DJF": djf_map, "MAM": mam_map}

    if staged_csv.exists():
        djf_map, mam_map = {}, {}
        with staged_csv.open("r", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                ty = int(r["target_year"])
                djf_map[ty] = float(r["djf_anom_mm_day"])
                mam_map[ty] = float(r["mam_anom_mm_day"])
        return {"DJF": djf_map, "MAM": mam_map}

    return {"DJF": {}, "MAM": {}}


# ===========================================================================
# 3. Exact L2 Multinomial Logistic Regression + Gaussian EMOS + 3-Regime Labels
# ===========================================================================

def _softmax(Z: np.ndarray) -> np.ndarray:
    Z = Z - np.max(Z, axis=1, keepdims=True)
    E = np.exp(Z)
    return E / np.sum(E, axis=1, keepdims=True)


def _fit_multinomial_l2(
    X_std: np.ndarray,
    y: np.ndarray,
    C: float,
    n_classes: int = 3,
    x0: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    n, d = X_std.shape
    Y = np.zeros((n, n_classes), dtype=np.float64)
    Y[np.arange(n), y] = 1.0
    inv_C = 1.0 / max(C, 1e-8)

    def loss_and_grad(params: np.ndarray) -> tuple[float, np.ndarray]:
        W = params[: d * n_classes].reshape(d, n_classes)
        b = params[d * n_classes :].reshape(1, n_classes)
        Z = X_std @ W + b
        P = _softmax(Z)
        nll = -float(np.sum(Y * np.log(np.clip(P, 1e-15, 1.0))))
        reg = 0.5 * inv_C * float(np.sum(W * W))
        diff = P - Y
        gW = X_std.T @ diff + inv_C * W
        gb = np.sum(diff, axis=0)
        return nll + reg, np.concatenate([gW.ravel(), gb.ravel()])

    init = np.zeros(d * n_classes + n_classes, dtype=np.float64) if x0 is None else x0
    res = minimize(loss_and_grad, init, jac=True, method="L-BFGS-B", options={"gtol": 1e-5, "ftol": 1e-9})
    W = res.x[: d * n_classes].reshape(d, n_classes)
    b = res.x[d * n_classes :].reshape(1, n_classes)
    return W, b


def fit_predict_logistic(
    X_tr: np.ndarray,
    y_tr: np.ndarray,
    X_te: np.ndarray,
    *,
    C_grid: tuple[float, ...] = (0.05, 0.2, 1.0, 3.0),
) -> np.ndarray:
    """L2 multinomial logistic with exact inner LOO-CV selection of C (warm-started from full fit)."""
    mu = np.mean(X_tr, axis=0, keepdims=True)
    sd = np.std(X_tr, axis=0, keepdims=True)
    sd = np.where(sd < 1e-8, 1.0, sd)
    Xt = (X_tr - mu) / sd
    Xs = (X_te - mu) / sd

    best_C, best_rps = C_grid[0], float("inf")
    best_wb: tuple[np.ndarray, np.ndarray] | None = None
    n_tr = len(y_tr)
    for C in C_grid:
        W_full, b_full = _fit_multinomial_l2(Xt, y_tr, C=C)
        x_warm = np.concatenate([W_full.ravel(), b_full.ravel()])
        oof = np.zeros((n_tr, 3), dtype=np.float64)
        ok = True
        for i in range(n_tr):
            m = np.ones(n_tr, dtype=bool)
            m[i] = False
            if len(np.unique(y_tr[m])) < 3:
                ok = False
                break
            W, b = _fit_multinomial_l2(Xt[m], y_tr[m], C=C, x0=x_warm)
            oof[i] = _softmax(Xt[i : i + 1] @ W + b)[0]
        if not ok:
            continue
        score = float(np.mean(rps_score(y_tr, oof)))
        if score < best_rps:
            best_rps = score
            best_C = C
            best_wb = (W_full, b_full)

    if best_wb is None:
        best_wb = _fit_multinomial_l2(Xt, y_tr, C=best_C)
    W, b = best_wb
    return _softmax(Xs @ W + b)


def fit_predict_gaussian_emos(
    fcst_tr: np.ndarray,
    y_anom_tr: np.ndarray,
    fcst_te: np.ndarray,
    q1: float,
    q2: float,
) -> np.ndarray:
    """Fold-internal Normal-Quantile EMOS calibration with physical non-negative slope (b >= 0).

    Transforms training targets to unit-variance empirical normal scores so that:
      (1) Skewed precipitation/runoff distributions never create spurious Gaussian-shape skill
          at zero correlation (at b = 0, probabilities equal exact climatology (1/3, 1/3, 1/3));
      (2) Enforcing b >= 0 prevents anti-correlated dynamical forecasts from flipping sign.
    """
    f_tr = np.asarray(fcst_tr, dtype=np.float64)
    y_tr = np.asarray(y_anom_tr, dtype=np.float64)
    f_te = np.asarray(fcst_te, dtype=np.float64)
    n = len(y_tr)

    # Normal-quantile transform of training target (exact standard normal marginals)
    order = np.argsort(y_tr, kind="mergesort")
    ranks = np.empty(n, dtype=np.float64)
    ranks[order] = np.arange(1, n + 1, dtype=np.float64)
    z_y = norm.ppf((ranks - 0.5) / n)
    z_y = (z_y - float(np.mean(z_y))) / max(float(np.std(z_y)), 1e-12)

    f_mu, f_sd = float(np.mean(f_tr)), float(np.std(f_tr)) + 1e-12
    fz_tr = (f_tr - f_mu) / f_sd
    fz_te = (f_te - f_mu) / f_sd

    lam = 3.0
    b = max(0.0, float(np.dot(fz_tr, z_y) / (np.dot(fz_tr, fz_tr) + lam)))
    resid = z_y - b * fz_tr
    sigma = max(float(np.sqrt(np.mean(resid ** 2))), 0.25)

    zq1 = float(norm.ppf(1.0 / 3.0))  # -0.430727
    zq2 = float(norm.ppf(2.0 / 3.0))  # +0.430727
    mu_te = b * fz_te
    p0 = norm.cdf((zq1 - mu_te) / sigma)
    p2 = 1.0 - norm.cdf((zq2 - mu_te) / sigma)
    p1 = np.clip(1.0 - p0 - p2, 0.0, 1.0)
    proba = np.clip(np.column_stack([p0, p1, p2]), 1e-6, 1.0)
    proba /= proba.sum(axis=1, keepdims=True)
    return proba


def make_fold_labels(
    years: np.ndarray,
    y_raw: np.ndarray,
    tr_mask: np.ndarray,
    *,
    regime: str = "frozen",
) -> tuple[np.ndarray, np.ndarray, tuple[float, float]]:
    yr_tr = years[tr_mask].astype(np.float64)
    y_tr = y_raw[tr_mask].astype(np.float64)
    if regime == "frozen":
        y_anom = y_raw - float(np.mean(y_tr))
    elif regime == "detrended":
        slope, intercept = np.polyfit(yr_tr, y_tr, 1)
        y_anom = y_raw - (slope * years.astype(np.float64) + intercept)
    else:
        raise ValueError(f"Unknown regime {regime}")

    q1, q2 = np.percentile(y_anom[tr_mask], [100.0 / 3.0, 200.0 / 3.0])
    labels = np.ones(len(y_anom), dtype=np.int64)
    labels[y_anom < q1] = 0
    labels[y_anom > q2] = 2
    return y_anom, labels, (float(q1), float(q2))


def evaluate_blocked_cv(
    years: np.ndarray,
    X: np.ndarray,
    y_raw: np.ndarray,
    *,
    regime: str = "frozen",
    n_folds: int = 5,
    purge_years: int = 1,
    block_len: int = 2,
    n_boot: int = 5000,
    emos_mode: bool = False,
) -> dict[str, Any]:
    n = len(years)
    fold_bounds = np.array_split(np.arange(n), n_folds)
    oof_y = np.zeros(n, dtype=np.int64)
    oof_p = np.zeros((n, 3), dtype=np.float64)
    oof_ref = np.zeros((n, 3), dtype=np.float64)

    for te_idx in fold_bounds:
        te_mask = np.zeros(n, dtype=bool)
        te_mask[te_idx] = True
        te_y_min, te_y_max = int(years[te_idx[0]]), int(years[te_idx[-1]])
        tr_mask = (years < te_y_min - purge_years) | (years > te_y_max + purge_years)

        y_anom, y_lab, (q1, q2) = make_fold_labels(years, y_raw, tr_mask, regime=regime)
        clim = np.bincount(y_lab[tr_mask], minlength=3).astype(np.float64)
        clim /= clim.sum()

        if emos_mode:
            proba = fit_predict_gaussian_emos(X[tr_mask, 0], y_anom[tr_mask], X[te_mask, 0], q1, q2)
        else:
            proba = fit_predict_logistic(X[tr_mask], y_lab[tr_mask], X[te_mask])

        oof_y[te_mask] = y_lab[te_mask]
        oof_p[te_mask] = proba
        oof_ref[te_mask] = clim[None, :]

    res = bootstrap_skill_ci(oof_y, oof_p, oof_ref, block_len=block_len, n_boot=n_boot)
    res["oof_years"] = years.tolist()
    res["oof_y"] = oof_y.tolist()
    res["oof_proba"] = np.round(oof_p, 5).tolist()
    res["oof_ref"] = np.round(oof_ref, 5).tolist()
    return res


def evaluate_fixed_holdout(
    years: np.ndarray,
    X: np.ndarray,
    y_raw: np.ndarray,
    *,
    train_end: int = 2007,
    test_start: int = 2009,
    regime: str = "frozen",
    block_len: int = 2,
    n_boot: int = 5000,
    emos_mode: bool = False,
) -> dict[str, Any]:
    tr = years <= train_end
    te = years >= test_start
    y_anom, y_lab, (q1, q2) = make_fold_labels(years, y_raw, tr, regime=regime)
    clim = np.bincount(y_lab[tr], minlength=3).astype(np.float64)
    clim /= clim.sum()

    if emos_mode:
        proba = fit_predict_gaussian_emos(X[tr, 0], y_anom[tr], X[te, 0], q1, q2)
    else:
        proba = fit_predict_logistic(X[tr], y_lab[tr], X[te])

    ref = np.broadcast_to(clim[None, :], proba.shape).copy()
    res = bootstrap_skill_ci(y_lab[te], proba, ref, block_len=block_len, n_boot=n_boot)
    res["test_class_counts"] = np.bincount(y_lab[te], minlength=3).tolist()
    res["train_class_counts"] = np.bincount(y_lab[tr], minlength=3).tolist()
    res["q_edges"] = [round(q1, 5), round(q2, 5)]
    res["oof_years"] = years[te].tolist()
    res["oof_y"] = y_lab[te].tolist()
    res["oof_proba"] = np.round(proba, 5).tolist()
    res["oof_ref"] = np.round(ref, 5).tolist()
    return res


def evaluate_trailing_rolling_holdout(
    years: np.ndarray,
    X: np.ndarray,
    y_raw: np.ndarray,
    *,
    test_start: int = 2009,
    test_end: int = 2023,
    window_years: int = 25,
    block_len: int = 2,
    n_boot: int = 5000,
    emos_mode: bool = False,
) -> dict[str, Any]:
    """Operational WMO/NOAA-style causal trailing-window tercile baseline (expanding/rolling up to window_years).

    For each test year t in [test_start, test_end], defines tercile edges and fits the model strictly on
    preceding years [t - window_years, t - 1] (zero look-ahead), updating the reference climate each year.
    """
    te_years, te_y, te_p, te_ref = [], [], [], []
    for i, ty in enumerate(years):
        if ty < test_start or ty > test_end:
            continue
        tr = (years >= ty - window_years) & (years <= ty - 1)
        if int(np.sum(tr)) < 15:
            continue
        y_anom, y_lab, (q1, q2) = make_fold_labels(years, y_raw, tr, regime="frozen")
        clim = np.bincount(y_lab[tr], minlength=3).astype(np.float64)
        clim /= clim.sum()
        if emos_mode:
            p_i = fit_predict_gaussian_emos(X[tr, 0], y_anom[tr], X[i : i + 1, 0], q1, q2)[0]
        else:
            p_i = fit_predict_logistic(X[tr], y_lab[tr], X[i : i + 1])[0]
        te_years.append(int(ty))
        te_y.append(int(y_lab[i]))
        te_p.append(p_i)
        te_ref.append(clim)

    ya = np.asarray(te_y, dtype=np.int64)
    pa = np.asarray(te_p, dtype=np.float64)
    ra = np.asarray(te_ref, dtype=np.float64)
    res = bootstrap_skill_ci(ya, pa, ra, block_len=block_len, n_boot=n_boot)
    res["window_years"] = window_years
    res["test_class_counts"] = np.bincount(ya, minlength=3).tolist()
    res["oof_years"] = te_years
    res["oof_y"] = ya.tolist()
    res["oof_proba"] = np.round(pa, 5).tolist()
    res["oof_ref"] = np.round(ra, 5).tolist()
    return res


# ===========================================================================
# 4. E3SMv3 S2S2D Dual Evaluation (Direct Dynamical + Internal Teleconnection)
# ===========================================================================

def evaluate_e3sm_s2s2d(
    e3sm_csv: Path,
    era5_exact: dict[str, dict[tuple[int, int], float]],
    era5_hydro: dict[str, dict[tuple[int, int], float]],
    oni_map: dict[tuple[int, str], float],
    cfsv2_djf: dict[int, float],
    *,
    n_boot: int = 5000,
) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    with e3sm_csv.open("r", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r.get("status", "ok") != "ok":
                continue
            rows.append(r)

    # Target specs: (init_month, label, lead_season, lead_months_tuple, target_year_offset)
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

    # Matched E3SM -> ERA5 target pairs (strictly matching physical runoff partitioning!)
    var_pairs = [
        ("tp_mm_day", "precip", era5_exact["tp_mm_day"]),
        ("t2m_C", "temp", era5_exact["t2m_C"]),
        ("qrunoff_mm_day", "ro_tot", era5_hydro["ro_tot_mm_day"]),
        ("qdrai_mm_day", "ssro", era5_hydro["ssro_mm_day"]),
        ("qover_mm_day", "sro", era5_hydro["sro_mm_day"]),
    ]

    # Pre-index rows by (init_month, init_year, member, lead_month)
    by_im: dict[tuple[int, int, str, int], dict[str, Any]] = {}
    cases_by_im: dict[int, set[int]] = defaultdict(set)
    for r in rows:
        im, iy, lm = int(r["init_month"]), int(r["init_year"]), int(r["lead_month"])
        by_im[(im, iy, r["member"], lm)] = r
        cases_by_im[im].add(iy)

    def _collect_seasonal_members(im: int, lmonths: tuple[int, int, int], col: str) -> dict[int, np.ndarray]:
        by_iy: dict[int, list[float]] = defaultdict(list)
        all_mems = [f"EN{k:02d}" for k in range(10)]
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
                if len(vals) == 3:
                    by_iy[iy].append(float(np.mean(vals)))
        return {iy: np.asarray(vs, dtype=np.float64) for iy, vs in by_iy.items() if len(vs) >= 3}

    results: dict[str, Any] = {
        "source_csv": str(e3sm_csv),
        "n_rows": len(rows),
        "n_may_cases": len(cases_by_im[5]),
        "n_nov_cases": len(cases_by_im[11]),
        "direct_dynamical": {},
        "enso_skill": {},
        "internal_teleconnection_fidelity": {},
        "head_to_head_djf_precip_1983_2019": {},
    }

    # --- 4A. Direct Dynamical Verification vs ERA5 across Leads 1-5 & all 5 variables ---
    for im, label, lead_seas, lmonths, yoff in target_specs:
        base_seas = label.replace("_Y2", "")
        for e3sm_col, short_var, obs_monthly in var_pairs:
            obs_seas = compute_seasonal_map(obs_monthly, base_seas, 1980, 2025)
            mem_by_iy = _collect_seasonal_members(im, lmonths, e3sm_col)

            valid_years, mem_rows, ens_means, obs_rows = [], [], [], []
            for iy in sorted(mem_by_iy):
                ty = iy + yoff
                if ty in obs_seas:
                    mv = mem_by_iy[iy]
                    valid_years.append(ty)
                    mem_rows.append(mv)
                    ens_means.append(float(np.mean(mv)))
                    obs_rows.append(obs_seas[ty])
            if len(valid_years) < 15:
                continue

            years_a = np.asarray(valid_years, dtype=int)
            obs_a = np.asarray(obs_rows, dtype=np.float64)
            em_a = np.asarray(ens_means, dtype=np.float64)
            mean_M = float(np.mean([len(m) for m in mem_rows]))

            for regime in ("frozen", "detrended"):
                n = len(years_a)
                folds = np.array_split(np.arange(n), 5)
                oof_y = np.zeros(n, dtype=np.int64)
                oof_p_emp = np.zeros((n, 3), dtype=np.float64)
                oof_p_emos = np.zeros((n, 3), dtype=np.float64)
                oof_ref = np.zeros((n, 3), dtype=np.float64)

                for te_idx in folds:
                    te_mask = np.zeros(n, dtype=bool)
                    te_mask[te_idx] = True
                    tr_mask = (years_a < years_a[te_idx[0]] - 1) | (years_a > years_a[te_idx[-1]] + 1)

                    y_anom, y_lab, (q1, q2) = make_fold_labels(years_a, obs_a, tr_mask, regime=regime)
                    clim = np.bincount(y_lab[tr_mask], minlength=3).astype(np.float64)
                    clim /= clim.sum()

                    # Empirical member-count probabilities (calibrated to E3SM's own fold terciles)
                    if regime == "frozen":
                        tr_mems = np.concatenate([mem_rows[i] for i in np.where(tr_mask)[0]])
                        mq1, mq2 = np.percentile(tr_mems, [100.0 / 3.0, 200.0 / 3.0])
                        slope_m, int_m = 0.0, 0.0
                    else:
                        # Detrend E3SM ensemble mean linearly on training fold
                        slope_m, int_m = np.polyfit(years_a[tr_mask].astype(float), em_a[tr_mask], 1)
                        tr_mems = np.concatenate([
                            mem_rows[i] - (slope_m * years_a[i] + int_m) for i in np.where(tr_mask)[0]
                        ])
                        mq1, mq2 = np.percentile(tr_mems, [100.0 / 3.0, 200.0 / 3.0])

                    for i in te_idx:
                        mv = mem_rows[i] - (slope_m * years_a[i] + int_m) if regime == "detrended" else mem_rows[i]
                        M = len(mv)
                        c0 = float(np.sum(mv < mq1))
                        c2 = float(np.sum(mv > mq2))
                        c1 = float(M - c0 - c2)
                        p = np.array([(c0 + 0.5) / (M + 1.5), (c1 + 0.5) / (M + 1.5), (c2 + 0.5) / (M + 1.5)])
                        oof_p_emp[i] = p / p.sum()
                        oof_y[i] = y_lab[i]
                        oof_ref[i] = clim

                    # Ensemble-mean Gaussian EMOS probabilities
                    em_adj = em_a - (slope_m * years_a + int_m) if regime == "detrended" else em_a
                    oof_p_emos[te_mask] = fit_predict_gaussian_emos(em_adj[tr_mask], y_anom[tr_mask], em_adj[te_mask], q1, q2)

                # Linear correlation (raw and detrended)
                if regime == "detrended":
                    so, io = np.polyfit(years_a.astype(float), obs_a, 1)
                    se, ie = np.polyfit(years_a.astype(float), em_a, 1)
                    corr_info = bootstrap_corr_ci(em_a - (se * years_a + ie), obs_a - (so * years_a + io), n_boot=n_boot)
                else:
                    corr_info = bootstrap_corr_ci(em_a, obs_a, n_boot=n_boot)

                key = f"init{im:02d}_{label}_L{lead_seas}_{short_var}_{regime}"
                results["direct_dynamical"][key] = {
                    "n_years": int(n),
                    "year_range": [int(years_a[0]), int(years_a[-1])],
                    "mean_members": round(mean_M, 2),
                    "ensmean_corr": corr_info,
                    "empirical_members": bootstrap_skill_ci(oof_y, oof_p_emp, oof_ref, block_len=2, n_boot=n_boot),
                    "ensmean_emos": bootstrap_skill_ci(oof_y, oof_p_emos, oof_ref, block_len=2, n_boot=n_boot),
                }

    # --- 4B. E3SMv3 Niño 3.4 Forecast Skill vs Observed ERA5 Niño 3.4 ---
    if "nino34_C" in era5_hydro:
        for im, label, lead_seas, lmonths, yoff in target_specs:
            base_seas = label.replace("_Y2", "")
            obs_n34 = compute_seasonal_map(era5_hydro["nino34_C"], base_seas, 1980, 2025)
            mem_n34 = _collect_seasonal_members(im, lmonths, "nino34_C")
            xs, ys, yrs = [], [], []
            for iy in sorted(mem_n34):
                ty = iy + yoff
                if ty in obs_n34:
                    xs.append(float(np.mean(mem_n34[iy])))
                    ys.append(obs_n34[ty])
                    yrs.append(ty)
            if len(yrs) >= 15:
                xa, ya = np.asarray(xs), np.asarray(ys)
                key = f"init{im:02d}_{label}_L{lead_seas}"
                results["enso_skill"][key] = {
                    "year_range": [yrs[0], yrs[-1]],
                    "bias_C": round(float(np.mean(xa - ya)), 3),
                    "corr_vs_era5_nino34": bootstrap_corr_ci(xa, ya, n_boot=n_boot),
                }

    # --- 4C. Internal E3SM Teleconnection Fidelity (DJF & MAM & JJA & SON) ---
    # Test: (i) E3SM internal Nino3.4(DJF) -> E3SM TVA var(DJF) [pooled members & ens mean]
    #       (ii) Obs SON ONI -> E3SM TVA var(DJF) vs Obs SON ONI -> ERA5 TVA var(DJF)
    for im, label, lmonths, yoff, oni_seas, oni_yoff in [
        (11, "NovInit_DJF_L1", (2, 3, 4), 1, "SON", 0),
        (5, "MayInit_DJF_L3", (8, 9, 10), 1, "MAM", 0),
        (11, "NovInit_MAM_L2", (5, 6, 7), 1, "SON", 0),
        (5, "MayInit_JJA_L1", (2, 3, 4), 0, "MAM", 0),
    ]:
        base_seas = label.split("_")[1]
        mem_n34 = _collect_seasonal_members(im, lmonths, "nino34_C")
        block: dict[str, Any] = {}
        for e3sm_col, short_var, obs_monthly in var_pairs[:4]:
            mem_v = _collect_seasonal_members(im, lmonths, e3sm_col)
            obs_s = compute_seasonal_map(obs_monthly, base_seas, 1980, 2025)
            # Paired member-level internal correlation (E3SM's own Nino3.4 -> E3SM's own TVA var)
            all_mems = [f"EN{k:02d}" for k in range(10)]
            pm_n34, pm_val = [], []
            em_n34, em_val, obs_val, oni_val, yrs = [], [], [], [], []
            for iy in sorted(set(mem_n34) & set(mem_v)):
                ty = iy + yoff
                if ty not in obs_s or (iy + oni_yoff, oni_seas) not in oni_map:
                    continue
                em_n34.append(float(np.mean(mem_n34[iy])))
                em_val.append(float(np.mean(mem_v[iy])))
                obs_val.append(obs_s[ty])
                oni_val.append(oni_map[(iy + oni_yoff, oni_seas)])
                yrs.append(ty)
                for mem in all_mems:
                    v_n = [by_im.get((im, iy, mem, lm), {}).get("nino34_C", "") for lm in lmonths]
                    v_y = [by_im.get((im, iy, mem, lm), {}).get(e3sm_col, "") for lm in lmonths]
                    if all(x != "" for x in v_n) and all(x != "" for x in v_y):
                        pm_n34.append(float(np.mean([float(x) for x in v_n])))
                        pm_val.append(float(np.mean([float(x) for x in v_y])))

            obs_n34_s = compute_seasonal_map(era5_hydro["nino34_C"], base_seas, 1980, 2025)
            obs_n34_matched = [obs_n34_s[y] for y in yrs if y in obs_n34_s]
            obs_val_matched = [obs_s[y] for y in yrs if y in obs_n34_s]

            block[short_var] = {
                "n_years": len(yrs),
                "n_member_years": len(pm_n34),
                "e3sm_internal_pooled_r_n34_to_tva": bootstrap_corr_ci(np.asarray(pm_n34), np.asarray(pm_val), block_len=3, n_boot=n_boot),
                "e3sm_internal_ensmean_r_n34_to_tva": bootstrap_corr_ci(np.asarray(em_n34), np.asarray(em_val), block_len=2, n_boot=n_boot),
                "era5_obs_r_n34_to_tva": bootstrap_corr_ci(np.asarray(obs_n34_matched), np.asarray(obs_val_matched), block_len=2, n_boot=n_boot),
                "obs_oni_to_e3sm_ensmean_r": bootstrap_corr_ci(np.asarray(oni_val), np.asarray(em_val), block_len=2, n_boot=n_boot),
                "obs_oni_to_era5_r": bootstrap_corr_ci(np.asarray(oni_val), np.asarray(obs_val), block_len=2, n_boot=n_boot),
            }
        results["internal_teleconnection_fidelity"][label] = block

    # --- 4D. Exact Matched-Years Head-to-Head on DJF Precip (1983-2019, N=36) ---
    # Compares Causal SON-ONI Logistic vs CFSv2-EMOS (Oct init) vs E3SM S2S2D (Nov init, EMOS & Emp)
    mem_djf_tp = _collect_seasonal_members(11, (2, 3, 4), "tp_mm_day")
    era5_djf_tp = compute_seasonal_map(era5_exact["tp_mm_day"], "DJF", 1983, 2024)
    common = sorted(
        ty for ty in era5_djf_tp
        if (ty - 1) in mem_djf_tp and ty in cfsv2_djf and (ty - 1, "SON") in oni_map
    )
    if len(common) >= 20:
        yrs_a = np.asarray(common, dtype=int)
        y_a = np.asarray([era5_djf_tp[y] for y in common], dtype=np.float64)
        x_oni = np.asarray([[oni_map[(y - 1, "SON")]] for y in common], dtype=np.float64)
        x_cfs = np.asarray([[cfsv2_djf[y]] for y in common], dtype=np.float64)
        x_e3sm = np.asarray([[float(np.mean(mem_djf_tp[y - 1]))] for y in common], dtype=np.float64)
        for regime in ("frozen", "detrended"):
            cv_oni = evaluate_blocked_cv(yrs_a, x_oni, y_a, regime=regime, emos_mode=False, n_boot=n_boot)
            cv_cfs = evaluate_blocked_cv(yrs_a, x_cfs, y_a, regime=regime, emos_mode=True, n_boot=n_boot)
            cv_e3s = evaluate_blocked_cv(yrs_a, x_e3sm, y_a, regime=regime, emos_mode=True, n_boot=n_boot)
            # Also blend: ONI + CFSv2 + E3SM (simple 2-var/3-var check? Keep pure models clean!)
            results["head_to_head_djf_precip_1983_2019"][regime] = {
                "n_years": len(common),
                "year_range": [int(yrs_a[0]), int(yrs_a[-1])],
                "oni_logistic": strip_oof(cv_oni),
                "cfsv2_emos": strip_oof(cv_cfs),
                "e3sm_emos": strip_oof(cv_e3s),
                "oni_vs_cfsv2": paired_bootstrap_diff(np.asarray(cv_oni["oof_y"]), np.asarray(cv_oni["oof_proba"]), np.asarray(cv_cfs["oof_proba"]), np.asarray(cv_oni["oof_ref"]), n_boot=n_boot),
                "oni_vs_e3sm": paired_bootstrap_diff(np.asarray(cv_oni["oof_y"]), np.asarray(cv_oni["oof_proba"]), np.asarray(cv_e3s["oof_proba"]), np.asarray(cv_oni["oof_ref"]), n_boot=n_boot),
                "cfsv2_vs_e3sm": paired_bootstrap_diff(np.asarray(cv_cfs["oof_y"]), np.asarray(cv_cfs["oof_proba"]), np.asarray(cv_e3s["oof_proba"]), np.asarray(cv_cfs["oof_ref"]), n_boot=n_boot),
            }

    return results


# ===========================================================================
# 5. Main Execution
# ===========================================================================

def main() -> int:
    ap = argparse.ArgumentParser(description="Option A Climate Services complete verification engine")
    ap.add_argument("--era5-exact-csv", type=Path, default=ERA5_EXACT_CSV)
    ap.add_argument("--era5-hydro-csv", type=Path, default=ERA5_HYDRO_CSV)
    ap.add_argument("--daymet-csv", type=Path, default=DAYMET_CSV)
    ap.add_argument("--index-cache", type=Path, default=INDEX_CACHE)
    ap.add_argument("--cfsv2-raw", type=Path, default=CFSV2_RAW)
    ap.add_argument("--cfsv2-staged-csv", type=Path, default=STAGED_DIR / "cfsv2_oct_tva_1982_2022.csv")
    ap.add_argument("--e3sm-csv", type=Path, default=E3SM_CSV)
    ap.add_argument("--out-dir", type=Path, default=PAPER_ROOT / "results")
    ap.add_argument("--n-boot", type=int, default=5000)
    args = ap.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)

    era5_exact = load_monthly_target_csv(args.era5_exact_csv)
    era5_hydro = load_monthly_target_csv(args.era5_hydro_csv)
    daymet_cols = load_monthly_target_csv(args.daymet_csv)
    oni_map = parse_oni_cpc(args.index_cache / "oni.ascii.txt")
    nao_monthly = parse_psl_matrix(args.index_cache / "nao.data")
    cfsv2_maps = load_and_stage_cfsv2_oct(args.cfsv2_raw, args.cfsv2_staged_csv, 1983, 2024)

    print(
        f"Loaded ERA5-exact ({len(era5_exact['tp_mm_day'])} mo), ERA5-hydro ({len(era5_hydro['ro_tot_mm_day'])} mo), "
        f"Daymet ({len(daymet_cols['tp_mm_day'])} mo), ONI ({len(oni_map)}), NAO ({len(nao_monthly)} mo), "
        f"CFSv2 Oct->DJF/MAM ({len(cfsv2_maps['DJF'])} yrs)"
    )

    summary: dict[str, Any] = {
        "metadata": {
            "n_boot": args.n_boot,
            "block_len_years": 2,
            "causal_oni_rule": "Exact CPC 3-month token matching prior season (zero OND/December leakage into DJF)",
            "era5_t2m_precip_source": "Exact calendar-month ERA5 1-deg (1980-2024) + Daymet V4 1-km (1980-2024)",
            "era5_runoff_soil_source": "Gap-free ERA5 Wave-7 weekly-block monthly archive (1980-04..2025-12)",
        },
        "nonstationarity_audit": {},
        "three_regime_sensitivity": {},
        "nao_anomaly_diagnosis": {},
        "blocked_cv_all_seasons_leads": {},
        "blocked_cv_runoff_and_soil": {},
        "cfsv2_probabilistic": {},
    }

    # --- A. Non-Stationarity Audit (1983-2007 vs 2009-2023 & linear trend 1983-2024) ---
    audit_sources = [
        ("ERA5", era5_exact, [("precip", "tp_mm_day"), ("temp", "t2m_C")]),
        ("Daymet", daymet_cols, [("precip", "tp_mm_day"), ("temp", "t2m_C")]),
        ("ERA5_Hydro", era5_hydro, [("ro_tot", "ro_tot_mm_day"), ("ssro", "ssro_mm_day"), ("sro", "sro_mm_day"), ("soil_root", "soil_root")]),
    ]
    for ds_name, cols, vlist in audit_sources:
        summary["nonstationarity_audit"][ds_name] = {}
        for seas in SEASONS:
            for var, col in vlist:
                s = compute_seasonal_map(cols[col], seas, 1983, 2024)
                yrs = np.asarray(sorted(s), dtype=float)
                vals = np.asarray([s[int(y)] for y in yrs], dtype=float)
                slope, _ = np.polyfit(yrs, vals, 1)
                early = vals[yrs <= 2007]
                late = vals[(yrs >= 2009) & (yrs <= 2023)]
                q1, q2 = np.percentile(early, [100.0 / 3.0, 200.0 / 3.0])
                lab_late = np.ones(len(late), dtype=int)
                lab_late[late < q1] = 0
                lab_late[late > q2] = 2
                summary["nonstationarity_audit"][ds_name][f"{seas}_{var}"] = {
                    "early_mean_1983_2007": round(float(np.mean(early)), 4),
                    "late_mean_2009_2023": round(float(np.mean(late)), 4),
                    "shift_late_minus_early": round(float(np.mean(late) - np.mean(early)), 4),
                    "trend_per_decade_1983_2024": round(float(slope * 10.0), 4),
                    "late_tercile_counts_frozen_low_near_high": np.bincount(lab_late, minlength=3).tolist(),
                }

    # --- B. Contemporaneous DJF NAO -> DJF Temp Anomaly + 3-Regime Comparison ---
    for ds_name, cols in [("ERA5", era5_exact), ("Daymet", daymet_cols)]:
        s_t = compute_seasonal_map(cols["t2m_C"], "DJF", 1983, 2023)
        s_nao = compute_seasonal_map(nao_monthly, "DJF", 1983, 2023)
        common = sorted(set(s_t) & set(s_nao))
        yrs = np.asarray(common, dtype=int)
        y_raw = np.asarray([s_t[y] for y in common], dtype=float)
        x_nao = np.asarray([[s_nao[y]] for y in common], dtype=float)

        res_frz = evaluate_fixed_holdout(yrs, x_nao, y_raw, regime="frozen", n_boot=args.n_boot)
        res_det = evaluate_fixed_holdout(yrs, x_nao, y_raw, regime="detrended", n_boot=args.n_boot)
        res_rol = evaluate_trailing_rolling_holdout(yrs, x_nao, y_raw, test_start=2009, test_end=2023, window_years=25, n_boot=args.n_boot)
        res_cv_frz = evaluate_blocked_cv(yrs, x_nao, y_raw, regime="frozen", n_boot=args.n_boot)
        res_cv_det = evaluate_blocked_cv(yrs, x_nao, y_raw, regime="detrended", n_boot=args.n_boot)

        summary["nao_anomaly_diagnosis"][ds_name] = {
            "corr_all_1983_2023": round(float(np.corrcoef(x_nao[:, 0], y_raw)[0, 1]), 4),
            "corr_train_le2007": round(float(np.corrcoef(x_nao[yrs <= 2007, 0], y_raw[yrs <= 2007])[0, 1]), 4),
            "corr_test_ge2009": round(float(np.corrcoef(x_nao[yrs >= 2009, 0], y_raw[yrs >= 2009])[0, 1]), 4),
            "holdout_2009_2023_frozen": strip_oof(res_frz),
            "holdout_2009_2023_detrended": strip_oof(res_det),
            "holdout_2009_2023_rolling25": strip_oof(res_rol),
            "blocked_cv_frozen": strip_oof(res_cv_frz),
            "blocked_cv_detrended": strip_oof(res_cv_det),
        }

    # --- B2. Three-Regime Operational Sensitivity (2009-2023 Holdout: Frozen vs Detrended vs Rolling-25yr) ---
    for ds_name, cols in [("ERA5", era5_exact), ("Daymet", daymet_cols)]:
        summary["three_regime_sensitivity"][ds_name] = {}
        # DJF Precip (SON ONI), DJF Temp (contemp NAO + SON ONI), JJA Temp (MAM ONI)
        for case_key, seas, var, col, pred_kind in [
            ("DJF_precip_SON_ONI", "DJF", "precip", "tp_mm_day", "SON_ONI"),
            ("DJF_temp_contemp_NAO", "DJF", "temp", "t2m_C", "DJF_NAO"),
            ("JJA_temp_MAM_ONI", "JJA", "temp", "t2m_C", "MAM_ONI"),
            ("SON_precip_JJA_ONI", "SON", "precip", "tp_mm_day", "JJA_ONI"),
        ]:
            y_ser = compute_seasonal_map(cols[col], seas, 1983, 2023)
            nao_djf = compute_seasonal_map(nao_monthly, "DJF", 1983, 2023)
            yl, xl, tl = [], [], []
            for ty in sorted(y_ser):
                if pred_kind == "SON_ONI" and (ty - 1, "SON") in oni_map:
                    xl.append([oni_map[(ty - 1, "SON")]])
                elif pred_kind == "DJF_NAO" and ty in nao_djf:
                    xl.append([nao_djf[ty]])
                elif pred_kind == "MAM_ONI" and (ty, "MAM") in oni_map:
                    xl.append([oni_map[(ty, "MAM")]])
                elif pred_kind == "JJA_ONI" and (ty, "JJA") in oni_map:
                    xl.append([oni_map[(ty, "JJA")]])
                else:
                    continue
                tl.append(ty)
                yl.append(y_ser[ty])
            ya, xa, ta = np.asarray(yl), np.asarray(xl), np.asarray(tl, dtype=int)
            summary["three_regime_sensitivity"][ds_name][case_key] = {
                "frozen_1983_2007": strip_oof(evaluate_fixed_holdout(ta, xa, ya, regime="frozen", n_boot=args.n_boot)),
                "detrended_fold": strip_oof(evaluate_fixed_holdout(ta, xa, ya, regime="detrended", n_boot=args.n_boot)),
                "rolling_25yr_causal": strip_oof(evaluate_trailing_rolling_holdout(ta, xa, ya, window_years=25, n_boot=args.n_boot)),
            }

    # --- C. All 4 Seasons x Leads 1..4 Seasons (3-12 Months), ERA5 & Daymet (Precip & Temp) ---
    nao_seas_cache = {s: compute_seasonal_map(nao_monthly, s, 1980, 2025) for s in SEASONS}
    sw_root_cache = {s: compute_seasonal_map(era5_hydro["soil_root"], s, 1980, 2025) for s in SEASONS}
    sw4_cache = {s: compute_seasonal_map(era5_hydro["sw4_tva"], s, 1980, 2025) for s in SEASONS}

    for ds_name, cols in [("ERA5", era5_exact), ("Daymet", daymet_cols)]:
        summary["blocked_cv_all_seasons_leads"][ds_name] = {}
        pers_cache = {
            (var, s): compute_seasonal_map(cols[col], s, 1980, 2024)
            for var, col in [("precip", "tp_mm_day"), ("temp", "t2m_C")]
            for s in SEASONS
        }
        for seas in SEASONS:
            for var, col in [("precip", "tp_mm_day"), ("temp", "t2m_C")]:
                y_ser = compute_seasonal_map(cols[col], seas, 1983, 2024)
                for lead in (1, 2, 3, 4):
                    yrs_l, x_oni_l, x_nao_l, x_both_l, x_soil_l, x_pers_l, y_l = [], [], [], [], [], [], []
                    for ty in sorted(y_ser):
                        iy, iseas = shift_season(seas, ty, lead)
                        if (iy, SEASON_TO_ONI_TOKEN[iseas]) not in oni_map:
                            continue
                        if iy not in nao_seas_cache[iseas] or iy not in pers_cache[(var, iseas)]:
                            continue
                        if iy not in sw_root_cache[iseas] or iy not in sw4_cache[iseas]:
                            continue
                        oni_v = oni_map[(iy, SEASON_TO_ONI_TOKEN[iseas])]
                        nao_v = nao_seas_cache[iseas][iy]
                        swr_v = sw_root_cache[iseas][iy]
                        sw4_v = sw4_cache[iseas][iy]
                        pers_v = pers_cache[(var, iseas)][iy]
                        yrs_l.append(ty)
                        x_oni_l.append([oni_v])
                        x_nao_l.append([nao_v])
                        x_both_l.append([oni_v, nao_v])
                        x_soil_l.append([oni_v if var == "precip" else nao_v, swr_v, sw4_v])
                        x_pers_l.append([pers_v])
                        y_l.append(y_ser[ty])

                    yrs_a = np.asarray(yrs_l, dtype=int)
                    y_a = np.asarray(y_l, dtype=np.float64)
                    X_main = np.asarray(x_oni_l if var == "precip" else x_nao_l, dtype=np.float64)
                    X_joint = np.asarray(x_both_l, dtype=np.float64)
                    X_tsoil = np.asarray(x_soil_l, dtype=np.float64)
                    X_pers = np.asarray(x_pers_l, dtype=np.float64)

                    for regime in ("frozen", "detrended"):
                        key = f"{seas}_{var}_L{lead}_{regime}"
                        res_main = evaluate_blocked_cv(yrs_a, X_main, y_a, regime=regime, n_boot=args.n_boot)
                        res_pers = evaluate_blocked_cv(yrs_a, X_pers, y_a, regime=regime, n_boot=args.n_boot)
                        res_joint = evaluate_blocked_cv(yrs_a, X_joint, y_a, regime=regime, n_boot=args.n_boot)
                        res_tsoil = evaluate_blocked_cv(yrs_a, X_tsoil, y_a, regime=regime, n_boot=args.n_boot)
                        summary["blocked_cv_all_seasons_leads"][ds_name][key] = {
                            "n": int(len(yrs_a)),
                            "main_predictor": "ONI" if var == "precip" else "NAO",
                            "logistic_main": strip_oof(res_main),
                            "logistic_oni_nao": strip_oof(res_joint),
                            "logistic_tele_plus_soil": strip_oof(res_tsoil),
                            "prob_persistence": strip_oof(res_pers),
                            "main_vs_persistence": paired_bootstrap_diff(
                                np.asarray(res_main["oof_y"]),
                                np.asarray(res_main["oof_proba"]),
                                np.asarray(res_pers["oof_proba"]),
                                np.asarray(res_main["oof_ref"]),
                                n_boot=args.n_boot,
                            ),
                        }

    # --- C2. ERA5 Seasonal Runoff (ro_tot, ssro, sro) x Leads 1..4 Seasons (1983-2024, N=42) ---
    runoff_vars = [("ro_tot", "ro_tot_mm_day"), ("ssro", "ssro_mm_day"), ("sro", "sro_mm_day")]
    runoff_cache = {
        (v, s): compute_seasonal_map(era5_hydro[c], s, 1980, 2025)
        for v, c in runoff_vars for s in SEASONS
    }
    for seas in SEASONS:
        for var, col in runoff_vars:
            y_ser = compute_seasonal_map(era5_hydro[col], seas, 1983, 2024)
            for lead in (1, 2, 3, 4):
                yrs_l, x_oni_l, x_soil_l, x_both_l, x_pers_l, y_l = [], [], [], [], [], []
                for ty in sorted(y_ser):
                    iy, iseas = shift_season(seas, ty, lead)
                    if (iy, SEASON_TO_ONI_TOKEN[iseas]) not in oni_map:
                        continue
                    if iy not in sw_root_cache[iseas] or iy not in sw4_cache[iseas] or iy not in runoff_cache[(var, iseas)]:
                        continue
                    oni_v = oni_map[(iy, SEASON_TO_ONI_TOKEN[iseas])]
                    swr_v = sw_root_cache[iseas][iy]
                    sw4_v = sw4_cache[iseas][iy]
                    pers_v = runoff_cache[(var, iseas)][iy]
                    yrs_l.append(ty)
                    x_oni_l.append([oni_v])
                    x_soil_l.append([swr_v, sw4_v])
                    x_both_l.append([oni_v, swr_v, sw4_v])
                    x_pers_l.append([pers_v])
                    y_l.append(y_ser[ty])

                yrs_a = np.asarray(yrs_l, dtype=int)
                y_a = np.asarray(y_l, dtype=np.float64)
                X_oni = np.asarray(x_oni_l, dtype=np.float64)
                X_soil = np.asarray(x_soil_l, dtype=np.float64)
                X_both = np.asarray(x_both_l, dtype=np.float64)
                X_pers = np.asarray(x_pers_l, dtype=np.float64)

                for regime in ("frozen", "detrended"):
                    key = f"{seas}_{var}_L{lead}_{regime}"
                    r_oni = evaluate_blocked_cv(yrs_a, X_oni, y_a, regime=regime, n_boot=args.n_boot)
                    r_soil = evaluate_blocked_cv(yrs_a, X_soil, y_a, regime=regime, n_boot=args.n_boot)
                    r_both = evaluate_blocked_cv(yrs_a, X_both, y_a, regime=regime, n_boot=args.n_boot)
                    r_pers = evaluate_blocked_cv(yrs_a, X_pers, y_a, regime=regime, n_boot=args.n_boot)
                    summary["blocked_cv_runoff_and_soil"][key] = {
                        "n": int(len(yrs_a)),
                        "oni_only": strip_oof(r_oni),
                        "soil_only": strip_oof(r_soil),
                        "oni_plus_soil": strip_oof(r_both),
                        "prob_persistence": strip_oof(r_pers),
                        "oni_soil_vs_oni": paired_bootstrap_diff(
                            np.asarray(r_both["oof_y"]),
                            np.asarray(r_both["oof_proba"]),
                            np.asarray(r_oni["oof_proba"]),
                            np.asarray(r_both["oof_ref"]),
                            n_boot=args.n_boot,
                        ),
                        "oni_soil_vs_persistence": paired_bootstrap_diff(
                            np.asarray(r_both["oof_y"]),
                            np.asarray(r_both["oof_proba"]),
                            np.asarray(r_pers["oof_proba"]),
                            np.asarray(r_both["oof_ref"]),
                            n_boot=args.n_boot,
                        ),
                    }

    # --- D. Operational Probabilistic CFSv2 (EMOS) vs Causal ONI Logistic (DJF L1 & MAM L2) ---
    for target_seas, lead_label in [("DJF", "L1"), ("MAM", "L2")]:
        cfs_map = cfsv2_maps.get(target_seas, {})
        if not cfs_map:
            continue
        summary["cfsv2_probabilistic"][f"{target_seas}_{lead_label}"] = {}
        for ds_name, cols in [("ERA5", era5_exact), ("Daymet", daymet_cols)]:
            y_ser = compute_seasonal_map(cols["tp_mm_day"], target_seas, 1983, 2024)
            # Match issue timing strictly: Oct-init CFSv2 is comparable to causal SON ONI (or JJA ONI for Oct 1)
            common = sorted(y for y in set(y_ser) & set(cfs_map) if (y - 1, "SON") in oni_map and (y - 1, "JAS") in oni_map)
            yrs_a = np.asarray(common, dtype=int)
            y_a = np.asarray([y_ser[y] for y in common], dtype=float)
            x_cfs = np.asarray([[cfs_map[y]] for y in common], dtype=float)
            x_oni_son = np.asarray([[oni_map[(y - 1, "SON")]] for y in common], dtype=float)
            x_oni_jas = np.asarray([[oni_map[(y - 1, "JAS")]] for y in common], dtype=float)

            summary["cfsv2_probabilistic"][f"{target_seas}_{lead_label}"][ds_name] = {}
            for regime in ("frozen", "detrended"):
                cv_cfs = evaluate_blocked_cv(yrs_a, x_cfs, y_a, regime=regime, emos_mode=True, n_boot=args.n_boot)
                cv_son = evaluate_blocked_cv(yrs_a, x_oni_son, y_a, regime=regime, emos_mode=False, n_boot=args.n_boot)
                cv_jas = evaluate_blocked_cv(yrs_a, x_oni_jas, y_a, regime=regime, emos_mode=False, n_boot=args.n_boot)
                m23 = yrs_a <= 2023
                ho_cfs = evaluate_fixed_holdout(yrs_a[m23], x_cfs[m23], y_a[m23], regime=regime, emos_mode=True, n_boot=args.n_boot)
                ho_son = evaluate_fixed_holdout(yrs_a[m23], x_oni_son[m23], y_a[m23], regime=regime, emos_mode=False, n_boot=args.n_boot)
                ho_cfs_rol = evaluate_trailing_rolling_holdout(yrs_a[m23], x_cfs[m23], y_a[m23], window_years=25, emos_mode=True, n_boot=args.n_boot)
                summary["cfsv2_probabilistic"][f"{target_seas}_{lead_label}"][ds_name][regime] = {
                    "n_cv": int(len(yrs_a)),
                    "year_range": [int(yrs_a[0]), int(yrs_a[-1])],
                    "cfsv2_corr": bootstrap_corr_ci(x_cfs[:, 0], y_a, n_boot=args.n_boot),
                    "cv_cfsv2_emos": strip_oof(cv_cfs),
                    "cv_oni_son_logistic": strip_oof(cv_son),
                    "cv_oni_jas_logistic": strip_oof(cv_jas),
                    "cv_cfsv2_vs_oni_son": paired_bootstrap_diff(np.asarray(cv_cfs["oof_y"]), np.asarray(cv_cfs["oof_proba"]), np.asarray(cv_son["oof_proba"]), np.asarray(cv_cfs["oof_ref"]), n_boot=args.n_boot),
                    "cv_cfsv2_vs_oni_jas": paired_bootstrap_diff(np.asarray(cv_cfs["oof_y"]), np.asarray(cv_cfs["oof_proba"]), np.asarray(cv_jas["oof_proba"]), np.asarray(cv_cfs["oof_ref"]), n_boot=args.n_boot),
                    "holdout_2009_2023_cfsv2_emos": strip_oof(ho_cfs),
                    "holdout_2009_2023_cfsv2_rolling25": strip_oof(ho_cfs_rol),
                    "holdout_2009_2023_oni_son_logistic": strip_oof(ho_son),
                }

    # --- E. E3SMv3 S2S2D Complete Dual Assessment ---
    if args.e3sm_csv.exists():
        summary["e3sm_s2s2d"] = evaluate_e3sm_s2s2d(
            args.e3sm_csv, era5_exact, era5_hydro, oni_map, cfsv2_maps.get("DJF", {}), n_boot=args.n_boot
        )

    out_json = args.out_dir / "option_a_verification_summary.json"
    out_json.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    # =========================================================================
    # Comprehensive Console Digest
    # =========================================================================
    print("\n" + "=" * 90)
    print("OPTION A (*CLIMATE SERVICES*) FULL VERIFICATION DIGEST")
    print("=" * 90)

    print("\n1) THREE-REGIME OPERATIONAL SENSITIVITY (2009-2023 HOLDOUT, ERA5 vs DAYMET):")
    for ds_name in ("ERA5", "Daymet"):
        print(f"  [{ds_name}]")
        for ck, block in summary["three_regime_sensitivity"][ds_name].items():
            parts = []
            for rk, lbl in [("frozen_1983_2007", "Frz"), ("rolling_25yr_causal", "Roll25"), ("detrended_fold", "Det")]:
                d = block[rk]
                parts.append(f"{lbl}: RPSS={d['rpss']['point']:+.3f} BSS={d['bss_multi']['point']:+.3f} Hit={d['hit']:.2f} cnt={d['test_class_counts']}")
            print(f"    {ck:22s} | " + " | ".join(parts))

    print("\n2) ERA5 SEASONAL RUNOFF & LAND-MEMORY (5-FOLD PURGED CV 1983-2024, N=42, DETRENDED):")
    print(f"  {'Case':20s} | {'ONI-only RPSS':19s} | {'Soil-only RPSS':19s} | {'ONI+Soil RPSS':19s} | {'Pers RPSS':11s} | {'REV_lo/hi':11s}")
    print("  " + "-" * 112)
    for seas in SEASONS:
        for var in ("ro_tot", "ssro", "sro"):
            for lead in (1, 2):
                k = f"{seas}_{var}_L{lead}_detrended"
                b = summary["blocked_cv_runoff_and_soil"][k]
                def _f(x):
                    s = "*" if x["sig_pos_95"] else " "
                    return f"{x['point']:+.3f}[{x['ci_lo']:+.2f},{x['ci_hi']:+.2f}]{s}"
                print(
                    f"  {seas+'_'+var+'_L'+str(lead):20s} | {_f(b['oni_only']['rpss']):19s} | "
                    f"{_f(b['soil_only']['rpss']):19s} | {_f(b['oni_plus_soil']['rpss']):19s} | "
                    f"{b['prob_persistence']['rpss']['point']:+.3f}       | "
                    f"{b['oni_plus_soil']['rev_low']['rev_max']:+.2f}/{b['oni_plus_soil']['rev_high']['rev_max']:+.2f}"
                )

    print("\n3) OPERATIONAL PROBABILISTIC CFSv2 (EMOS) vs CAUSAL ONI LOGISTIC (1983-2023, N=41):")
    for sk, sblock in summary["cfsv2_probabilistic"].items():
        for ds_name in ("ERA5", "Daymet"):
            for reg in ("frozen", "detrended"):
                b = sblock[ds_name][reg]
                cc = b["cv_cfsv2_emos"]["rpss"]
                cs = b["cv_oni_son_logistic"]["rpss"]
                cj = b["cv_oni_jas_logistic"]["rpss"]
                dv = b["cv_cfsv2_vs_oni_son"]
                print(
                    f"  {sk:6s} {ds_name:6s} {reg:9s} | r_cfs={b['cfsv2_corr']['r']:+.3f} | "
                    f"CFSv2-EMOS={cc['point']:+.3f}[{cc['ci_lo']:+.3f},{cc['ci_hi']:+.3f}] | "
                    f"SON-ONI={cs['point']:+.3f}[{cs['ci_lo']:+.3f},{cs['ci_hi']:+.3f}] | "
                    f"JAS-ONI={cj['point']:+.3f} | d(CFS-SON)={dv['delta_rpss']:+.3f} (p={dv['p_two_sided']:.3f})"
                )

    if "e3sm_s2s2d" in summary:
        e3 = summary["e3sm_s2s2d"]
        print(f"\n4) E3SMv3 S2S2D DIRECT DYNAMICAL VERIFICATION vs ERA5 ({e3['n_may_cases']} May + {e3['n_nov_cases']} Nov cases, DETRENDED):")
        print(f"  {'Init/Target/Lead/Var':30s} | {'N(M)':8s} | {'r_ens [95% CI]':20s} | {'EmpMem RPSS':19s} | {'EMOS RPSS':19s}")
        print("  " + "-" * 108)
        for k, b in sorted(e3["direct_dynamical"].items()):
            if not k.endswith("_detrended"):
                continue
            rc = b["ensmean_corr"]
            re = b["empirical_members"]["rpss"]
            rm = b["ensmean_emos"]["rpss"]
            se = "*" if re["sig_pos_95"] else " "
            sm = "*" if rm["sig_pos_95"] else " "
            shortk = k.replace("_detrended", "")
            print(
                f"  {shortk:30s} | {b['n_years']:2d}({b['mean_members']:4.1f}) | "
                f"{rc['r']:+.3f}[{rc['ci_lo']:+.2f},{rc['ci_hi']:+.2f}]   | "
                f"{re['point']:+.3f}[{re['ci_lo']:+.2f},{re['ci_hi']:+.2f}]{se} | "
                f"{rm['point']:+.3f}[{rm['ci_lo']:+.2f},{rm['ci_hi']:+.2f}]{sm}"
            )

        print("\n5) E3SMv3 S2S2D NINO-3.4 FORECAST SKILL vs ERA5 NINO-3.4:")
        for k, b in e3["enso_skill"].items():
            rc = b["corr_vs_era5_nino34"]
            print(f"  {k:20s}: r={rc['r']:+.3f} [{rc['ci_lo']:+.3f}, {rc['ci_hi']:+.3f}] (p={rc['p_two_sided']:.4f}), bias={b['bias_C']:+.2f} C, N={rc['n']}")

        print("\n6) E3SMv3 INTERNAL TELECONNECTION FIDELITY (NINO3.4 / ONI -> TVA):")
        for lk, blk in e3["internal_teleconnection_fidelity"].items():
            print(f"  [{lk}]")
            for sv, d in blk.items():
                print(
                    f"    {sv:8s}: E3SM_int_pool r={d['e3sm_internal_pooled_r_n34_to_tva']['r']:+.3f} (n={d['n_member_years']}), "
                    f"E3SM_ensmean r={d['e3sm_internal_ensmean_r_n34_to_tva']['r']:+.3f} | "
                    f"ERA5_obs r(n34)={d['era5_obs_r_n34_to_tva']['r']:+.3f} | "
                    f"ObsONI->E3SM r={d['obs_oni_to_e3sm_ensmean_r']['r']:+.3f} vs ObsONI->ERA5 r={d['obs_oni_to_era5_r']['r']:+.3f}"
                )

        print("\n7) MATCHED-YEARS HEAD-TO-HEAD DJF PRECIP (1983-2019):")
        for reg, b in e3["head_to_head_djf_precip_1983_2019"].items():
            print(
                f"  {reg:9s} (N={b['n_years']}): ONI-Log RPSS={b['oni_logistic']['rpss']['point']:+.3f} | "
                f"CFSv2-EMOS={b['cfsv2_emos']['rpss']['point']:+.3f} | "
                f"E3SM-EMOS={b['e3sm_emos']['rpss']['point']:+.3f} | "
                f"p(ONI vs CFS)={b['oni_vs_cfsv2']['p_two_sided']:.3f}, p(ONI vs E3SM)={b['oni_vs_e3sm']['p_two_sided']:.3f}"
            )

    print(f"\nSaved full JSON results -> {out_json} ({out_json.stat().st_size / 1e3:.1f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
