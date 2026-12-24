#!/usr/bin/env python3
"""
Lux-native OLCF extractor resolving Co-Scientist Pass 1 Critiques C3 and C4
for the *Climate Services* seasonal-to-annual (3-15 month) paper.

Strictly compliant with HEADWATER/AGENTS.md Rule 7 (zero pandas/shapely/netCDF4 needed):
  - Pure numpy + stdlib + headwater.nc_reader.NetCDFReader (with hw_h5 on PYTHONPATH).
  - Auto-sizes ProcessPoolExecutor workers from SLURM_CPUS_ON_NODE (16 CPUs/GPU slice).
  - Strictly decoupled from HEADWATER-FM's 7-day weekly cube: aggregates exact calendar
    months directly from standalone daily 1-deg ERA5 archives on OLCF Orion Lustre!

What it produces (compact < 3 MB total, non-destructive — never overwrites v1 CSVs):
  1. `data_staged/era5_tva_exact_monthly_hydro_1980_2025.csv`:
     Exact calendar-month (YYYY-MM) means for 1980-01 .. 2025-12 across FOUR spatial masks:
       - Legacy bounding box (`34.0-37.8 N, 90.5-81.0 W`, unprefixed drop-in columns)
       - True HUC-06 Tennessee River watershed (`huc06_*`, ~40,900 mi^2 via sub-cell overlap)
       - Upper/Eastern Appalachian TVA (`east_*`, HUC-06 east of -84.5 W: Blue Ridge / Valley & Ridge)
       - Middle/Lower Central-West TVA (`cw_*`, HUC-06 west of -84.5 W: Plateau / Highland Rim)
     Fixes BOTH C3 defects:
       - Exact calendar-day grouping: for accumulated 24h fields (`tp`, `sro`, `ssro`) whose
         stamp date D is the 24h sum ending 00:00 UTC on D (D-1 01:00..D 00:00 UTC), maps
         each stamp D to true calendar day `D - 1 day` (zero cross-month hour leakage!).
       - Extracts 24h `t2m_daily_mean` (00..23 UTC) alongside `t2m_00utc` (00 UTC instantaneous)
         to resolve & quantitatively document the +0.39..+2.18 C warm T2m offset in C3.
       - Includes exact calendar-month ocean-masked `nino34_C` and `gulf_sst_C` (supports C7
         strictly causal trailing-window Nino-3.4 sensitivity check).
  2. `data_staged/e3sm_s2s2d_huc06_monthly_10mem.csv`:
     All ~77 E3SMv3 S2S2D cases x up to 10 members x 24 lead months masked to `huc06`,
     `east`, and `cw` (plus `box` parity check and internal `nino34_C`, `gulf_C`).
  3. `data_staged/lux_exact_era5_huc06_qc.json`:
     Automated QC receipt recording polygon source, WGS84 areas, 2022-2023 seam parity,
     and exact-calendar correlation/bias/tercile-flip audit vs. `tva_monthly_means_1980_2024.csv`.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import os
import sys
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import numpy as np

# Ensure sibling script + HEADWATER / hw_h5 on Lux are importable
SCRIPT_DIR = Path(__file__).resolve().parent
PAPER_DIR = SCRIPT_DIR.parent
for _p in (
    str(SCRIPT_DIR),
    os.environ.get("HEADWATER_REPO_ROOT", ""),
    "/lustre/orion/geo172/proj-shared/water4energy/HEADWATER",
    "/lustre/orion/geo172/proj-shared/water4energy/lux-python/hw_h5",
):
    if _p and Path(_p).is_dir() and _p not in sys.path:
        sys.path.insert(0, _p)

import extract_e3sm_s2s2d_olcf as s2d_base  # noqa: E402

# Legacy rectangular bounding box (for exact before/after C3/C4 comparison)
LAT_S, LAT_N = 34.0, 37.8
LON_W, LON_E = -90.5, -81.0

# Sub-basin divide matching fetch_usgs_expanded.py:
#   east         (-84.5..E): Clinch (-83.40), French Broad (-83.16), Little (-83.71), Powell (-83.09)
#   central_west (W..-84.5): Emory (-84.56), Sequatchie (-85.49), Paint Rock (-86.31), Buffalo (-87.83)
EAST_WEST_LON_SPLIT = -84.5

WGS84_A_KM = 6378.137
WGS84_E2 = 0.0066943799901413165
KM2_TO_MI2 = 0.3861021585424458

# Default OLCF Orion Lustre paths (verified in HEADWATER Wave 6C/7 scripts)
DEFAULT_GEOJSON_CANDIDATES = (
    Path("/lustre/orion/proj-shared/geo172/y3c/tva_elf52_final/boundaries/elf52_regions.geojson"),
    Path("/lustre/orion/geo172/proj-shared/y3c/tva_elf52_final/boundaries/elf52_regions.geojson"),
)
DEFAULT_DAILY_ROOTS = (
    Path("/lustre/orion/world-shared/geo172"),
    Path("/lustre/orion/geo172/proj-shared/water4energy/trainingData"),
)
DEFAULT_SOIL_STORE = Path("/lustre/orion/geo172/proj-shared/water4energy/era5_wb2/1deg_00utc_19781001_20221231")
DEFAULT_STAGE_2325 = Path("/lustre/orion/geo172/proj-shared/water4energy/HEADWATER/runs/wave7_20261218/staging_2023_2025")
DEFAULT_V2_CUBES = (
    Path("/lustre/orion/geo172/proj-shared/water4energy/HEADWATER/runs/wave7_20261218/era5_fm_v2_1980_2025_cube.npz"),
    Path("/lustre/orion/geo172/proj-shared/water4energy/HEADWATER/runs/wave6c_20261216/era5_fm_v2_1980_2022_cube.npz"),
)
DEFAULT_SLOW0 = Path("/lustre/orion/geo172/proj-shared/water4energy/trainingData/headwater_examples_slow/example_train_19800405.npz")
DEFAULT_S2D_ROOT = Path("/lustre/orion/lrn105/proj-shared/shix/S2S2D")

SOIL_STORE_START = np.datetime64("1978-10-01", "D")
SOIL_STORE_DAYS = 16163  # 1978-10-01 .. 2022-12-31 inclusive

# Embedded USGS HUC-06 (Region 06 — Tennessee River Watershed, ~40,900 mi^2 / ~105,900 km^2)
# boundary polygon fallback in WGS84 (lon_deg_west_neg, lat_deg_north), traced clockwise from
# Paducah, KY mouth around the Cumberland/Ohio, SW VA, Blue Ridge, Coosa/Mobile, and Tombigbee/
# Mississippi divides. Used ONLY if elf52_regions.geojson is unavailable or unreadable.
EMBEDDED_HUC06_RING: list[tuple[float, float]] = [
    (-88.55, 37.07),  # Paducah, KY (mouth at Ohio River)
    (-88.18, 36.98),  # Land Between the Lakes east divide
    (-88.02, 36.68),  # KY/TN border east of Kentucky Lake
    (-87.78, 36.28),  # Humphreys/Dickson divide
    (-87.35, 36.02),  # Duck River north divide (W)
    (-86.80, 35.85),  # Duck River north divide (Maury/Williamson)
    (-86.25, 35.72),  # Rutherford/Bedford divide
    (-85.75, 35.62),  # Coffee/Warren/Van Buren divide
    (-85.30, 35.75),  # Cumberland Plateau (Cumberland/White)
    (-84.95, 36.08),  # Emory headwaters north divide (Morgan/Fentress)
    (-84.55, 36.28),  # Campbell/Scott divide
    (-84.08, 36.52),  # Powell/Cumberland Gap divide (Claiborne/Bell)
    (-83.62, 36.68),  # Lee County, VA (Powell headwaters)
    (-83.05, 36.88),  # Wise/Scott/Dickenson, VA (Clinch headwaters)
    (-82.42, 37.08),  # Russell/Buchanan, VA
    (-81.82, 37.22),  # Tazewell, VA (Clinch/Holston NE tip)
    (-81.45, 36.95),  # Smyth/Wythe, VA (Holston headwaters)
    (-81.55, 36.55),  # Grayson VA / Ashe NC (Watauga/Blue Ridge)
    (-81.82, 36.15),  # Avery/Mitchell, NC (Nolichucky/French Broad)
    (-82.12, 35.78),  # McDowell/Buncombe, NC (Blue Ridge crest)
    (-82.38, 35.42),  # Henderson/Polk, NC (French Broad SE headwaters)
    (-82.82, 35.12),  # Transylvania/Jackson, NC (Tuckasegee/Little TN)
    (-83.32, 34.92),  # Rabun/Towns, GA (Little TN / Hiwassee headwaters)
    (-83.88, 34.74),  # Union/Fannin, GA (Toccoa/Ocoee headwaters)
    (-84.42, 34.82),  # Fannin/Murray, GA (Conasauga divide)
    (-84.92, 34.96),  # Catoosa/Walker, GA (Chickamauga Creek)
    (-85.42, 34.68),  # Lookout Mountain / Dade GA / DeKalb AL
    (-85.72, 34.35),  # Sand Mountain / DeKalb/Marshall AL (Guntersville bend)
    (-86.28, 34.18),  # Blount/Cullman AL (southernmost TVA rim)
    (-86.95, 34.26),  # Cullman/Winston AL (Bankhead/Sipsey divide)
    (-87.62, 34.38),  # Franklin/Marion AL (Bear Creek headwaters)
    (-88.18, 34.48),  # Itawamba/Tishomingo MS (Tombigbee divide)
    (-88.38, 34.92),  # Alcorn MS / McNairy TN (Pickwick west rim)
    (-88.42, 35.42),  # Chester/Henderson TN (Beech/Big Sandy divide)
    (-88.35, 35.95),  # Carroll/Henry TN (Big Sandy west rim)
    (-88.42, 36.48),  # Calloway/Marshall KY (Clarks River)
    (-88.55, 37.07),  # Close at Paducah
]


# ===========================================================================
# 1. Pure-NumPy Polygon Geometry & Exact WGS84 Sub-Cell Fractional Masks (C4)
# ===========================================================================

def wgs84_cell_area_km2(lat_deg: np.ndarray, dlat_deg: np.ndarray, dlon_deg: np.ndarray) -> np.ndarray:
    """Exact WGS84 ellipsoidal surface area element dA (km^2)."""
    phi = np.deg2rad(lat_deg)
    sin_p = np.sin(phi)
    cos_p = np.cos(phi)
    dphi = np.deg2rad(np.abs(dlat_deg))
    dlam = np.deg2rad(np.abs(dlon_deg))
    denom = 1.0 - WGS84_E2 * sin_p * sin_p
    return (WGS84_A_KM ** 2) * (1.0 - WGS84_E2) * cos_p / (denom * denom) * dphi * dlam


def _points_in_ring(px: np.ndarray, py: np.ndarray, ring: np.ndarray) -> np.ndarray:
    """Vectorized even-odd ray-casting point-in-polygon (pure NumPy, zero external deps)."""
    x0 = ring[:-1, 0]
    y0 = ring[:-1, 1]
    x1 = ring[1:, 0]
    y1 = ring[1:, 1]
    inside = np.zeros(px.shape[0], dtype=bool)
    for i in range(x0.shape[0]):
        yi0, yi1 = y0[i], y1[i]
        xi0, xi1 = x0[i], x1[i]
        cond = (yi0 > py) != (yi1 > py)
        if not np.any(cond):
            continue
        x_int = (xi1 - xi0) * (py[cond] - yi0) / (yi1 - yi0 + 1e-30) + xi0
        inside[cond] ^= px[cond] < x_int
    return inside


def _normalize_ring(coords: list[list[float]] | list[tuple[float, float]]) -> np.ndarray:
    arr = np.asarray(coords, dtype=np.float64)[:, :2]
    if arr.shape[0] >= 3 and not np.allclose(arr[0], arr[-1]):
        arr = np.vstack([arr, arr[0:1]])
    return arr


def load_huc06_polygons(geojson_path: Path | None = None) -> tuple[list[tuple[np.ndarray, list[np.ndarray], tuple[float, float, float, float]]], str]:
    """Load HUC-06 Tennessee River watershed polygons from Lustre GeoJSON or embedded fallback.

    Returns list of `(exterior_ring, [hole_rings], (x0, y0, x1, y1))` parts and source tag.
    """
    cands: list[Path] = []
    if geojson_path is not None:
        cands.append(geojson_path)
    cands.extend(DEFAULT_GEOJSON_CANDIDATES)

    for cand in cands:
        try:
            if not cand.is_file():
                continue
            raw = json.loads(cand.read_text(encoding="utf-8"))
            parts: list[tuple[np.ndarray, list[np.ndarray], tuple[float, float, float, float]]] = []
            for feat in raw.get("features", []):
                geom = feat.get("geometry") or {}
                gtype = geom.get("type")
                if gtype == "Polygon":
                    poly_list = [geom["coordinates"]]
                elif gtype == "MultiPolygon":
                    poly_list = geom["coordinates"]
                else:
                    continue
                for rings in poly_list:
                    ext = _normalize_ring(rings[0])
                    holes = [_normalize_ring(h) for h in rings[1:]]
                    bbox = (
                        float(ext[:, 0].min()),
                        float(ext[:, 1].min()),
                        float(ext[:, 0].max()),
                        float(ext[:, 1].max()),
                    )
                    parts.append((ext, holes, bbox))
            if parts:
                return parts, f"geojson:{cand}"
        except Exception:
            continue

    ext = _normalize_ring(EMBEDDED_HUC06_RING)
    bbox = (float(ext[:, 0].min()), float(ext[:, 1].min()), float(ext[:, 0].max()), float(ext[:, 1].max()))
    return [(ext, [], bbox)], "embedded_huc06_fallback"


def points_in_huc06(
    px: np.ndarray,
    py: np.ndarray,
    parts: list[tuple[np.ndarray, list[np.ndarray], tuple[float, float, float, float]]],
) -> np.ndarray:
    """Return boolean mask for points inside the union of all HUC-06 polygon parts."""
    inside = np.zeros(px.shape[0], dtype=bool)
    for ext, holes, (x0, y0, x1, y1) in parts:
        cand = (~inside) & (px >= x0) & (px <= x1) & (py >= y0) & (py <= y1)
        if not np.any(cand):
            continue
        idx = np.flatnonzero(cand)
        hit = _points_in_ring(px[idx], py[idx], ext)
        if np.any(hit) and holes:
            h_idx = idx[hit]
            for hring in holes:
                in_h = _points_in_ring(px[h_idx], py[h_idx], hring)
                if np.any(in_h):
                    hit[np.flatnonzero(hit)[in_h]] = False
                    h_idx = idx[hit]
                    if h_idx.size == 0:
                        break
        inside[idx[hit]] = True
    return inside


def _infer_1d_bounds(centers: np.ndarray) -> np.ndarray:
    """Infer cell [lo, hi] bounds for a sorted 1D coordinate array."""
    c = np.asarray(centers, dtype=np.float64)
    if c.size == 1:
        return np.array([[c[0] - 0.5, c[0] + 0.5]], dtype=np.float64)
    diffs = np.diff(c)
    mid = 0.5 * (c[:-1] + c[1:])
    lo = np.empty_like(c)
    hi = np.empty_like(c)
    lo[0] = c[0] - 0.5 * diffs[0]
    lo[1:] = mid
    hi[:-1] = mid
    hi[-1] = c[-1] + 0.5 * diffs[-1]
    return np.stack([np.minimum(lo, hi), np.maximum(lo, hi)], axis=1)


def build_regular_grid_domain_weights(
    lat_1d: np.ndarray,
    lon_1d_360: np.ndarray,
    land_mask_2d: np.ndarray | None,
    huc06_parts: list[tuple[np.ndarray, list[np.ndarray], tuple[float, float, float, float]]],
    sub_k: int = 16,
) -> tuple[dict[str, np.ndarray], dict[str, float]]:
    """Compute exact normalized WGS84 fractional weights for `box`, `huc06`, `east`, `cw` on a 2D regular grid."""
    lat = np.asarray(lat_1d, dtype=np.float64)
    lon180 = ((np.asarray(lon_1d_360, dtype=np.float64) + 180.0) % 360.0) - 180.0
    lat_b = _infer_1d_bounds(lat)
    # Infer dlon robustly across 0/360 seam
    lon360 = np.mod(lon_1d_360, 360.0)
    dlon_med = float(np.median(np.abs(np.diff(np.sort(lon360))))) if lon360.size > 1 else 1.0
    lon_lo = lon180 - 0.5 * dlon_med
    lon_hi = lon180 + 0.5 * dlon_med

    nlat, nlon = lat.size, lon180.size
    lm = np.ones((nlat, nlon), dtype=np.float64) if land_mask_2d is None else np.clip(np.asarray(land_mask_2d, dtype=np.float64), 0.0, 1.0)

    # Candidate bbox enclosing both legacy box and HUC-06
    p_x0 = min(LON_W, min(b[0] for _, _, b in huc06_parts)) - dlon_med
    p_x1 = max(LON_E, max(b[2] for _, _, b in huc06_parts)) + dlon_med
    p_y0 = min(LAT_S, min(b[1] for _, _, b in huc06_parts)) - 1.0
    p_y1 = max(LAT_N, max(b[3] for _, _, b in huc06_parts)) + 1.0

    cand_la = np.flatnonzero((lat_b[:, 1] >= p_y0) & (lat_b[:, 0] <= p_y1))
    cand_lo = np.flatnonzero((lon_hi >= p_x0) & (lon_lo <= p_x1))

    # 1. Legacy bounding box (exact cell-center inclusion, matching v1 extract_e3sm_s2s2d_olcf.py)
    w_box_raw = np.zeros((nlat, nlon), dtype=np.float64)
    in_box_la = (lat >= LAT_S) & (lat <= LAT_N)
    in_box_lo = (lon180 >= LON_W) & (lon180 <= LON_E)
    dlat_arr = lat_b[:, 1] - lat_b[:, 0]
    cell_area_lat = wgs84_cell_area_km2(lat, dlat_arr, np.full_like(lat, dlon_med))
    w_box_raw[np.ix_(in_box_la, in_box_lo)] = cell_area_lat[in_box_la, None] * lm[np.ix_(in_box_la, in_box_lo)]

    # 2. Sub-cell fractional WGS84 integration for HUC-06 + East/Central-West sub-basins
    w_huc_raw = np.zeros((nlat, nlon), dtype=np.float64)
    w_east_raw = np.zeros((nlat, nlon), dtype=np.float64)
    w_cw_raw = np.zeros((nlat, nlon), dtype=np.float64)

    u = (np.arange(sub_k, dtype=np.float64) + 0.5) / float(sub_k)
    for i in cand_la:
        y_sub = lat_b[i, 0] + u * (lat_b[i, 1] - lat_b[i, 0])
        dy_sub = (lat_b[i, 1] - lat_b[i, 0]) / float(sub_k)
        dx_sub = dlon_med / float(sub_k)
        da_sub_lat = wgs84_cell_area_km2(y_sub, np.full_like(y_sub, dy_sub), np.full_like(y_sub, dx_sub))
        for j in cand_lo:
            if lm[i, j] <= 0.0:
                continue
            x_sub = lon_lo[j] + u * dlon_med
            xx, yy = np.meshgrid(x_sub, y_sub, indexing="xy")
            da_2d = np.broadcast_to(da_sub_lat[:, None], xx.shape)
            px = xx.ravel()
            py = yy.ravel()
            hit = points_in_huc06(px, py, huc06_parts)
            if not np.any(hit):
                continue
            da_flat = da_2d.ravel() * lm[i, j]
            w_huc_raw[i, j] = float(np.sum(da_flat[hit]))
            east_m = hit & (px >= EAST_WEST_LON_SPLIT)
            cw_m = hit & (px < EAST_WEST_LON_SPLIT)
            if np.any(east_m):
                w_east_raw[i, j] = float(np.sum(da_flat[east_m]))
            if np.any(cw_m):
                w_cw_raw[i, j] = float(np.sum(da_flat[cw_m]))

    raw_map = {"box": w_box_raw, "huc06": w_huc_raw, "east": w_east_raw, "cw": w_cw_raw}
    areas_km2 = {k: float(np.sum(v)) for k, v in raw_map.items()}
    norm_map = {
        k: (v / areas_km2[k] if areas_km2[k] > 0.0 else np.zeros_like(v))
        for k, v in raw_map.items()
    }
    return norm_map, areas_km2


def _weighted_dot(arr_2d: np.ndarray, w_2d: np.ndarray) -> float:
    valid = np.isfinite(arr_2d) & (w_2d > 0.0)
    if not np.any(valid):
        return float("nan")
    ws = float(np.sum(w_2d[valid]))
    return float(np.sum(arr_2d[valid] * w_2d[valid]) / ws) if ws > 0.0 else float("nan")


# ===========================================================================
# 2. Exact Calendar-Month ERA5 Extraction (1980-2025) from Daily 1-deg Archives
# ===========================================================================

def _find_first_dir(base_cands: tuple[Path, ...], sub: str) -> Path | None:
    for b in base_cands:
        p = b / sub
        if p.is_dir():
            return p
    return None


def _load_ocean_sst_weights(lat_full: np.ndarray, lon_full: np.ndarray, slow0: Path, sro_dir: Path) -> np.ndarray:
    """Build exact ocean-masked cos-lat weights for (nino34, gulf) on global 180x360 grid."""
    ocean: np.ndarray | None = None
    if slow0.is_file():
        try:
            with np.load(slow0) as r0:
                lsm = np.asarray(r0["condition"][0, 19], dtype=np.float32)
            ocean = lsm < 0.1
        except Exception:
            ocean = None
    if ocean is None:
        # Fallback: ocean cells are NaN in sro_2019.npz
        with np.load(sro_dir / "sro_2019.npz") as rs:
            ocean = ~np.isfinite(np.asarray(rs["sro"][15], dtype=np.float32))
    cos_lat = np.cos(np.deg2rad(lat_full))[:, None]
    boxes = (
        ((-5.0, 5.0), (190.0, 240.0)),   # nino34
        ((18.0, 30.0), (262.0, 280.0)),  # gulf_sst
    )
    W = np.zeros((2, 180 * 360), dtype=np.float64)
    for k, (la_r, lo_r) in enumerate(boxes):
        m = ((lat_full >= la_r[0]) & (lat_full <= la_r[1]))[:, None] & ((lon_full >= lo_r[0]) & (lon_full <= lo_r[1]))[None, :] & ocean
        ww = np.where(m, cos_lat, 0.0)
        W[k] = (ww / max(float(ww.sum()), 1e-12)).ravel()
    return W


def _date_to_ym(d: np.datetime64, shift_days: int = 0) -> str:
    d_adj = d + np.timedelta64(shift_days, "D")
    s = str(d_adj)
    return s[:7]


def _fmt(v: float, nd: int = 5) -> str:
    return f"{v:.{nd}f}" if np.isfinite(v) else ""


def extract_exact_era5_monthly(
    out_csv: Path,
    qc_out: dict[str, Any],
    huc06_parts: list[tuple[np.ndarray, list[np.ndarray], tuple[float, float, float, float]]],
    daily_root_override: Path | None = None,
    soil_store: Path = DEFAULT_SOIL_STORE,
    stage_2325: Path = DEFAULT_STAGE_2325,
    exact_ref_csv: Path | None = None,
) -> None:
    t0 = time.perf_counter()
    roots = (daily_root_override,) + DEFAULT_DAILY_ROOTS if daily_root_override else DEFAULT_DAILY_ROOTS
    t2m_dir = _find_first_dir(roots, "t2m_1deg_daily")
    tp_dir = _find_first_dir(roots, "tp_1deg_daily")
    sro_dir = _find_first_dir(roots, "sro_1deg_daily")
    ssro_dir = _find_first_dir(roots, "ssro_1deg_daily")
    if not (t2m_dir and tp_dir and sro_dir and ssro_dir):
        raise FileNotFoundError(
            f"Missing daily 1-deg ERA5 directories under {roots}: "
            f"t2m={t2m_dir}, tp={tp_dir}, sro={sro_dir}, ssro={ssro_dir}"
        )

    lat_full = np.arange(-89.5, 90.0, 1.0, dtype=np.float64)
    lon_full = np.arange(0.0, 360.0, 1.0, dtype=np.float64)

    # Determine land mask on global 180x360 grid (exact match to sro valid land cells)
    with np.load(sro_dir / "sro_2019.npz") as rs:
        land_global = np.isfinite(np.asarray(rs["sro"][15], dtype=np.float32)).astype(np.float64)

    # Determine 32x40 crop indices used by stage_2325/arco_daily_{2023..2025}.npz
    lat0, lon0 = 110, 255  # default: lat=20.5..51.5, lon=255..294
    for v2c in DEFAULT_V2_CUBES:
        if v2c.is_file():
            with np.load(v2c) as z:
                lat_c = np.asarray(z["lat_crop"], dtype=np.float64)
                lon_c = np.asarray(z["lon_crop"], dtype=np.float64)
                lat0 = int(round(float(lat_c[0]) + 89.5))
                lon0 = int(round(float(lon_c[0])))
            break
    lat1, lon1 = lat0 + 32, lon0 + 40

    # Build exact WGS84 domain weights on global 180x360 and slice to 32x40 crop (100% identical weights!)
    w_global, areas_km2 = build_regular_grid_domain_weights(lat_full, lon_full, land_global, huc06_parts, sub_k=16)
    w_crop = {k: v[lat0:lat1, lon0:lon1] for k, v in w_global.items()}
    for k in ("box", "huc06", "east", "cw"):
        assert abs(float(np.sum(w_crop[k])) - 1.0) < 1e-9, f"Domain {k} fell outside 32x40 crop!"

    # Also build unmasked (all-cell) box weights matching tva_monthly_means_1980_2024.csv check
    sst_W = _load_ocean_sst_weights(lat_full, lon_full, DEFAULT_SLOW0, sro_dir)

    qc_out["era5_grid_areas_km2"] = {k: round(v, 1) for k, v in areas_km2.items()}
    qc_out["era5_grid_areas_mi2"] = {k: round(v * KM2_TO_MI2, 1) for k, v in areas_km2.items()}
    qc_out["era5_box_to_huc06_area_ratio"] = round(areas_km2["box"] / max(areas_km2["huc06"], 1e-9), 3)
    qc_out["era5_sources"] = {
        "t2m_dir": str(t2m_dir),
        "tp_dir": str(tp_dir),
        "sro_dir": str(sro_dir),
        "ssro_dir": str(ssro_dir),
        "soil_store": str(soil_store),
        "stage_2325": str(stage_2325),
    }

    # Accumulators: acc[ym][col] = list of daily floats
    acc: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    # Diagnostic unshifted tp for QC comparison against shifted (D-1) exact calendar day
    acc_tp_unshifted: dict[str, list[float]] = defaultdict(list)

    def _push_domains(ym: str, var_suffix: str, field_crop: np.ndarray, include_unprefixed_box: bool = True) -> None:
        v_box = _weighted_dot(field_crop, w_crop["box"])
        v_huc = _weighted_dot(field_crop, w_crop["huc06"])
        v_e = _weighted_dot(field_crop, w_crop["east"])
        v_cw = _weighted_dot(field_crop, w_crop["cw"])
        if include_unprefixed_box and np.isfinite(v_box):
            acc[ym][var_suffix].append(v_box)
        if np.isfinite(v_huc):
            acc[ym][f"huc06_{var_suffix}"].append(v_huc)
        if np.isfinite(v_e):
            acc[ym][f"east_{var_suffix}"].append(v_e)
        if np.isfinite(v_cw):
            acc[ym][f"cw_{var_suffix}"].append(v_cw)

    # ---- A. T2m (1980-2022 from t2m_1deg_daily: exact 24h daily mean + 00utc diagnostic + SSTs) ----
    print("[ERA5] Reading daily t2m (1980-2022)...", flush=True)
    for yr in range(1980, 2023):
        fp = t2m_dir / f"t2m_{yr}.npz"
        with np.load(fp) as f:
            dates = np.asarray(f["dates"], dtype="datetime64[D]")
            t_mean = np.asarray(f["t2m_daily_mean"], dtype=np.float32)
            t_00 = np.asarray(f["t2m_00utc"], dtype=np.float32)
        t_mean_c = t_mean[:, lat0:lat1, lon0:lon1] - 273.15
        t_00_c = t_00[:, lat0:lat1, lon0:lon1] - 273.15
        # Ocean SST boxes from 00 UTC global t2m (exact parity with HEADWATER)
        sst_vals = t_00.reshape(dates.size, -1).astype(np.float64) @ sst_W.T - 273.15
        for di, d in enumerate(dates):
            ym = _date_to_ym(d, shift_days=0)
            _push_domains(ym, "t2m_C", t_mean_c[di])
            _push_domains(ym, "t2m_00utc_C", t_00_c[di])
            if np.isfinite(sst_vals[di, 0]):
                acc[ym]["nino34_C"].append(float(sst_vals[di, 0]))
            if np.isfinite(sst_vals[di, 1]):
                acc[ym]["gulf_sst_C"].append(float(sst_vals[di, 1]))

    # ---- B. Precipitation (1980-2022 from tp_1deg_daily; stamp D = 24h ending 00 UTC on D -> true day D-1!) ----
    print("[ERA5] Reading daily tp (1980-2022, exact D-1 calendar shift)...", flush=True)
    for yr in range(1980, 2023):
        fp = tp_dir / f"tp_{yr}.npz"
        with np.load(fp) as f:
            dates = np.asarray(f["dates"], dtype="datetime64[D]")
            tp = np.maximum(np.asarray(f["tp"], dtype=np.float32)[:, lat0:lat1, lon0:lon1] * 1000.0, 0.0)
        for di, d in enumerate(dates):
            ym_exact = _date_to_ym(d, shift_days=-1)
            if ym_exact >= "1980-01":
                _push_domains(ym_exact, "tp_mm_day", tp[di])
            ym_raw = _date_to_ym(d, shift_days=0)
            v_box = _weighted_dot(tp[di], w_crop["box"])
            if np.isfinite(v_box):
                acc_tp_unshifted[ym_raw].append(v_box)

    # ---- C. Separated Daily Runoff (1980-2025 from sro_1deg_daily + ssro_1deg_daily; true day D-1!) ----
    print("[ERA5] Reading daily sro & ssro (1980-2025, exact D-1 calendar shift)...", flush=True)
    for yr in range(1980, 2026):
        fps = sro_dir / f"sro_{yr}.npz"
        fpb = ssro_dir / f"ssro_{yr}.npz"
        if not (fps.is_file() and fpb.is_file()):
            continue
        with np.load(fps) as fs, np.load(fpb) as fb:
            dates = np.asarray(fs["dates"], dtype="datetime64[D]")
            sro = np.asarray(fs["sro"], dtype=np.float32)[:, lat0:lat1, lon0:lon1] * 1000.0
            ssro = np.asarray(fb["ssro"], dtype=np.float32)[:, lat0:lat1, lon0:lon1] * 1000.0
        for di, d in enumerate(dates):
            ym_exact = _date_to_ym(d, shift_days=-1)
            if ym_exact < "1980-01":
                continue
            s_d = np.where(np.isfinite(sro[di]), np.maximum(sro[di], 0.0), np.nan)
            b_d = np.where(np.isfinite(ssro[di]), np.maximum(ssro[di], 0.0), np.nan)
            if not (np.any(np.isfinite(s_d)) and np.any(np.isfinite(b_d))):
                continue
            r_d = s_d + b_d
            _push_domains(ym_exact, "sro_mm_day", s_d)
            _push_domains(ym_exact, "ssro_mm_day", b_d)
            _push_domains(ym_exact, "ro_tot_mm_day", r_d)

    # ---- D. Daily Soil Moisture & Snow (1980-2022 from era5_wb2 memmaps, 00 UTC on exact day D) ----
    if soil_store.is_dir():
        print("[ERA5] Reading daily swvl2/3/4 & snow_depth (1980-2022 from era5_wb2)...", flush=True)
        mm_sw2 = np.memmap(soil_store / "volumetric_soil_water_layer_2.f32", mode="r", dtype="<f4", shape=(SOIL_STORE_DAYS, 180, 360))
        mm_sw3 = np.memmap(soil_store / "volumetric_soil_water_layer_3.f32", mode="r", dtype="<f4", shape=(SOIL_STORE_DAYS, 180, 360))
        mm_sw4 = np.memmap(soil_store / "volumetric_soil_water_layer_4.f32", mode="r", dtype="<f4", shape=(SOIL_STORE_DAYS, 180, 360))
        mm_sd = np.memmap(soil_store / "snow_depth.f32", mode="r", dtype="<f4", shape=(SOIL_STORE_DAYS, 180, 360))

        i0 = int((np.datetime64("1980-01-01", "D") - SOIL_STORE_START).astype(int))
        i1 = int((np.datetime64("2022-12-31", "D") - SOIL_STORE_START).astype(int)) + 1
        # Process year by year to keep RAM tiny
        for yr in range(1980, 2023):
            ys = int((np.datetime64(f"{yr}-01-01", "D") - SOIL_STORE_START).astype(int))
            ye = int((np.datetime64(f"{yr}-12-31", "D") - SOIL_STORE_START).astype(int)) + 1
            ys = max(i0, ys)
            ye = min(i1, ye)
            sw2_c = np.clip(np.asarray(mm_sw2[ys:ye, lat0:lat1, lon0:lon1], dtype=np.float32), 0.0, 1.0)
            sw3_c = np.clip(np.asarray(mm_sw3[ys:ye, lat0:lat1, lon0:lon1], dtype=np.float32), 0.0, 1.0)
            sw4_c = np.clip(np.asarray(mm_sw4[ys:ye, lat0:lat1, lon0:lon1], dtype=np.float32), 0.0, 1.0)
            sd_c = np.maximum(np.asarray(mm_sd[ys:ye, lat0:lat1, lon0:lon1], dtype=np.float32) * 1000.0, 0.0)
            sw23_c = 0.5 * (sw2_c + sw3_c)
            d_arr = SOIL_STORE_START + np.arange(ys, ye, dtype="timedelta64[D]")
            for di, d in enumerate(d_arr):
                ym = _date_to_ym(d, shift_days=0)
                _push_domains(ym, "sw23", sw23_c[di])
                _push_domains(ym, "sw4", sw4_c[di])
                v2 = _weighted_dot(sw2_c[di], w_crop["box"])
                v3 = _weighted_dot(sw3_c[di], w_crop["box"])
                vsd = _weighted_dot(sd_c[di], w_crop["box"])
                if np.isfinite(v2):
                    acc[ym]["swvl2"].append(v2)
                if np.isfinite(v3):
                    acc[ym]["swvl3"].append(v3)
                if np.isfinite(vsd):
                    acc[ym]["snow_swe_mm"].append(vsd)
    else:
        print(f"[ERA5] WARNING: soil_store not found at {soil_store}", flush=True)

    # ---- E. 2023-2025 Extension (from Wave-7 staging_2023_2025: exact daily sw23/sw4/sw1/sd/tp/sst + 2022-12 seam check) ----
    seam_diffs: dict[str, float] = {}
    if stage_2325.is_dir():
        print("[ERA5] Reading staged 2023-2025 daily ERA5 (plus 2022-12 seam check)...", flush=True)
        # 2022-12-31 tp lives on stamp 2023-01-01 inside local_tp_202210_202501.npz!
        lt_path = stage_2325 / "local_tp_202210_202501.npz"
        if lt_path.is_file():
            with np.load(lt_path) as lt:
                lt_dates = np.asarray(lt["dates"], dtype="datetime64[D]")
                lt_tp = np.maximum(np.asarray(lt["tp_m"], dtype=np.float32)[:, lat0:lat1, lon0:lon1] * 1000.0, 0.0)
            for di, d in enumerate(lt_dates):
                if d < np.datetime64("2023-01-01", "D"):
                    continue  # 2022 stamps already read from tp_2022.npz
                ym_exact = _date_to_ym(d, shift_days=-1)  # stamp 2023-01-01 -> 2022-12-31!
                _push_domains(ym_exact, "tp_mm_day", lt_tp[di])
                ym_raw = _date_to_ym(d, shift_days=0)
                vb = _weighted_dot(lt_tp[di], w_crop["box"])
                if np.isfinite(vb):
                    acc_tp_unshifted[ym_raw].append(vb)

        # Seam parity check on 2022-12 from arco_daily_2022.npz
        a22 = stage_2325 / "arco_daily_2022.npz"
        if a22.is_file() and "2022-12" in acc and acc["2022-12"].get("sw23"):
            with np.load(a22) as a:
                ad = np.asarray(a["dates"], dtype="datetime64[D]")
                m_dec = np.array([str(x)[:7] == "2022-12" for x in ad])
                if np.any(m_dec):
                    rz_dec = float(np.mean([_weighted_dot(x, w_crop["box"]) for x in np.asarray(a["rz_crop"][m_dec], dtype=np.float32)]))
                    sw4_dec = float(np.mean([_weighted_dot(x, w_crop["box"]) for x in np.asarray(a["sw4_crop"][m_dec], dtype=np.float32)]))
                    t00_dec = float(np.mean([_weighted_dot(x, w_crop["box"]) for x in (np.asarray(a["t2m_crop"][m_dec], dtype=np.float32) - 273.15)]))
                    seam_diffs["2022-12_sw23_abs_diff"] = round(abs(rz_dec - float(np.mean(acc["2022-12"]["sw23"]))), 6)
                    seam_diffs["2022-12_sw4_abs_diff"] = round(abs(sw4_dec - float(np.mean(acc["2022-12"]["sw4"]))), 6)
                    if acc["2022-12"].get("t2m_00utc_C"):
                        seam_diffs["2022-12_t2m_00utc_abs_diff"] = round(abs(t00_dec - float(np.mean(acc["2022-12"]["t2m_00utc_C"]))), 6)

        for yr in (2023, 2024, 2025):
            afp = stage_2325 / f"arco_daily_{yr}.npz"
            if not afp.is_file():
                continue
            with np.load(afp) as a:
                dates = np.asarray(a["dates"], dtype="datetime64[D]")
                t2m_00 = np.asarray(a["t2m_crop"], dtype=np.float32) - 273.15
                rz_c = np.clip(np.asarray(a["rz_crop"], dtype=np.float32), 0.0, 1.0)
                sw4_c = np.clip(np.asarray(a["sw4_crop"], dtype=np.float32), 0.0, 1.0)
                sd_c = np.maximum(np.asarray(a["sd_crop_m"], dtype=np.float32) * 1000.0, 0.0)
                sst5 = np.asarray(a["sst5"], dtype=np.float32) - 273.15  # [0]=nino34, [2]=gulf
                tp_arco = np.asarray(a["tp_arco_crop_m"], dtype=np.float32) * 1000.0
            for di, d in enumerate(dates):
                ym = _date_to_ym(d, shift_days=0)
                _push_domains(ym, "t2m_00utc_C", t2m_00[di])
                _push_domains(ym, "sw23", rz_c[di])
                _push_domains(ym, "sw4", sw4_c[di])
                vsd = _weighted_dot(sd_c[di], w_crop["box"])
                if np.isfinite(vsd):
                    acc[ym]["snow_swe_mm"].append(vsd)
                if np.isfinite(sst5[di, 0]):
                    acc[ym]["nino34_C"].append(float(sst5[di, 0]))
                if np.isfinite(sst5[di, 2]):
                    acc[ym]["gulf_sst_C"].append(float(sst5[di, 2]))
                # ARCO tp covers 2025-02-01..2025-12-31 (stamp D >= 2025-02-01 -> true day D-1 >= 2025-01-31)
                if d >= np.datetime64("2025-02-01", "D") and np.all(np.isfinite(tp_arco[di])):
                    ym_tp = _date_to_ym(d, shift_days=-1)
                    _push_domains(ym_tp, "tp_mm_day", np.maximum(tp_arco[di], 0.0))
    qc_out["era5_2022_2023_seam_diffs"] = seam_diffs

    # ---- F. Write Compact Exact-Calendar Monthly CSV ----
    fieldnames = [
        "month", "n_days_t2m", "n_days_tp", "n_days_ro", "n_days_sw",
        # Legacy box (drop-in column names + aliases for verify_seasonal_suite / verify_v2)
        "t2m_C", "t2m_00utc_C", "tp_mm_day",
        "sro_mm_day", "ssro_mm_day", "ro_tot_mm_day",
        "swvl2", "swvl3", "soil_root", "sw23_tva", "swvl4", "sw4_tva",
        "snow_swe_mm", "nino34_C", "gulf_sst_C",
        # HUC-06 Tennessee River Watershed (~36k-41k mi^2 depending on polygon)
        "huc06_t2m_C", "huc06_t2m_00utc_C", "huc06_tp_mm_day",
        "huc06_sro_mm_day", "huc06_ssro_mm_day", "huc06_ro_tot_mm_day",
        "huc06_sw23", "huc06_sw4",
        # HUC-06 Upper/Eastern Appalachian Sub-basin (lon >= -84.5 W)
        "east_t2m_C", "east_t2m_00utc_C", "east_tp_mm_day",
        "east_sro_mm_day", "east_ssro_mm_day", "east_ro_tot_mm_day",
        "east_sw23", "east_sw4",
        # HUC-06 Middle/Lower Central-West Sub-basin (lon < -84.5 W)
        "cw_t2m_C", "cw_t2m_00utc_C", "cw_tp_mm_day",
        "cw_sro_mm_day", "cw_ssro_mm_day", "cw_ro_tot_mm_day",
        "cw_sw23", "cw_sw4",
    ]

    def _m(ym: str, col: str) -> float:
        vals = acc[ym].get(col)
        return float(np.mean(vals)) if vals else float("nan")

    months_sorted = sorted(ym for ym in acc if "1980-01" <= ym <= "2025-12")
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    written_rows: dict[str, dict[str, float]] = {}
    with out_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        for ym in months_sorted:
            sw23_b = _m(ym, "sw23")
            sw4_b = _m(ym, "sw4")
            row_f = {
                "t2m_C": _m(ym, "t2m_C"),
                "t2m_00utc_C": _m(ym, "t2m_00utc_C"),
                "tp_mm_day": _m(ym, "tp_mm_day"),
                "sro_mm_day": _m(ym, "sro_mm_day"),
                "ssro_mm_day": _m(ym, "ssro_mm_day"),
                "ro_tot_mm_day": _m(ym, "ro_tot_mm_day"),
                "swvl2": _m(ym, "swvl2"),
                "swvl3": _m(ym, "swvl3"),
                "soil_root": sw23_b,
                "sw23_tva": sw23_b,
                "swvl4": sw4_b,
                "sw4_tva": sw4_b,
                "snow_swe_mm": _m(ym, "snow_swe_mm"),
                "nino34_C": _m(ym, "nino34_C"),
                "gulf_sst_C": _m(ym, "gulf_sst_C"),
                "huc06_t2m_C": _m(ym, "huc06_t2m_C"),
                "huc06_t2m_00utc_C": _m(ym, "huc06_t2m_00utc_C"),
                "huc06_tp_mm_day": _m(ym, "huc06_tp_mm_day"),
                "huc06_sro_mm_day": _m(ym, "huc06_sro_mm_day"),
                "huc06_ssro_mm_day": _m(ym, "huc06_ssro_mm_day"),
                "huc06_ro_tot_mm_day": _m(ym, "huc06_ro_tot_mm_day"),
                "huc06_sw23": _m(ym, "huc06_sw23"),
                "huc06_sw4": _m(ym, "huc06_sw4"),
                "east_t2m_C": _m(ym, "east_t2m_C"),
                "east_t2m_00utc_C": _m(ym, "east_t2m_00utc_C"),
                "east_tp_mm_day": _m(ym, "east_tp_mm_day"),
                "east_sro_mm_day": _m(ym, "east_sro_mm_day"),
                "east_ssro_mm_day": _m(ym, "east_ssro_mm_day"),
                "east_ro_tot_mm_day": _m(ym, "east_ro_tot_mm_day"),
                "east_sw23": _m(ym, "east_sw23"),
                "east_sw4": _m(ym, "east_sw4"),
                "cw_t2m_C": _m(ym, "cw_t2m_C"),
                "cw_t2m_00utc_C": _m(ym, "cw_t2m_00utc_C"),
                "cw_tp_mm_day": _m(ym, "cw_tp_mm_day"),
                "cw_sro_mm_day": _m(ym, "cw_sro_mm_day"),
                "cw_ssro_mm_day": _m(ym, "cw_ssro_mm_day"),
                "cw_ro_tot_mm_day": _m(ym, "cw_ro_tot_mm_day"),
                "cw_sw23": _m(ym, "cw_sw23"),
                "cw_sw4": _m(ym, "cw_sw4"),
            }
            written_rows[ym] = row_f
            row_s: dict[str, Any] = {
                "month": ym,
                "n_days_t2m": len(acc[ym].get("t2m_C", [])),
                "n_days_tp": len(acc[ym].get("tp_mm_day", [])),
                "n_days_ro": len(acc[ym].get("ro_tot_mm_day", [])),
                "n_days_sw": len(acc[ym].get("sw23", [])),
            }
            for k, v in row_f.items():
                row_s[k] = _fmt(v, 5)
            w.writerow(row_s)

    # ---- G. Built-in C3 Parity Audit vs Staged Exact Calendar-Month ERA5 ----
    if exact_ref_csv is not None and exact_ref_csv.is_file():
        ref: dict[str, tuple[float, float]] = {}
        with exact_ref_csv.open("r", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if r.get("t2m_C") and r.get("tp_mm_day"):
                    ref[r["month"]] = (float(r["t2m_C"]), float(r["tp_mm_day"]))
        ov_t = sorted(ym for ym in ref if ym in written_rows and np.isfinite(written_rows[ym]["t2m_C"]))
        ov_p = sorted(ym for ym in ref if ym in written_rows and np.isfinite(written_rows[ym]["tp_mm_day"]))
        if ov_t:
            a_t = np.array([written_rows[ym]["t2m_C"] for ym in ov_t])
            a_00 = np.array([written_rows[ym]["t2m_00utc_C"] for ym in ov_t])
            b_t = np.array([ref[ym][0] for ym in ov_t])
            qc_out["c3_parity_t2m_daily_mean_vs_ref"] = {
                "n_months": len(ov_t),
                "r": round(float(np.corrcoef(a_t, b_t)[0, 1]), 6),
                "mean_bias_C": round(float(np.mean(a_t - b_t)), 4),
                "rmse_C": round(float(np.sqrt(np.mean((a_t - b_t) ** 2))), 4),
                "t2m_00utc_minus_daily_mean_C": round(float(np.mean(a_00 - a_t)), 4),
                "t2m_00utc_minus_ref_C": round(float(np.mean(a_00 - b_t)), 4),
            }
        if ov_p:
            a_p = np.array([written_rows[ym]["tp_mm_day"] for ym in ov_p])
            b_p = np.array([ref[ym][1] for ym in ov_p])
            u_p = np.array([float(np.mean(acc_tp_unshifted[ym])) for ym in ov_p if acc_tp_unshifted.get(ym)])
            b_pu = np.array([ref[ym][1] for ym in ov_p if acc_tp_unshifted.get(ym)])
            qc_out["c3_parity_tp_vs_ref"] = {
                "n_months": len(ov_p),
                "shifted_D_minus_1_r": round(float(np.corrcoef(a_p, b_p)[0, 1]), 6),
                "shifted_D_minus_1_bias_mm_day": round(float(np.mean(a_p - b_p)), 5),
                "shifted_D_minus_1_rmse_mm_day": round(float(np.sqrt(np.mean((a_p - b_p) ** 2))), 5),
                "unshifted_D_r": round(float(np.corrcoef(u_p, b_pu)[0, 1]), 6) if len(u_p) > 5 else None,
                "unshifted_D_rmse_mm_day": round(float(np.sqrt(np.mean((u_p - b_pu) ** 2))), 5) if len(u_p) > 5 else None,
            }

    qc_out["era5_months_written"] = len(months_sorted)
    qc_out["era5_wall_sec"] = round(time.perf_counter() - t0, 2)
    print(
        f"[ERA5] DONE: {len(months_sorted)} exact calendar months -> {out_csv} "
        f"({out_csv.stat().st_size / 1e3:.1f} KB) in {qc_out['era5_wall_sec']:.1f}s",
        flush=True,
    )


# ===========================================================================
# 3. HUC-06 + Sub-Basin E3SMv3 S2S2D Extraction (C4 Spatial Masking)
# ===========================================================================

_WORKER_HUC06_PARTS: list[tuple[np.ndarray, list[np.ndarray], tuple[float, float, float, float]]] = []

HUC_ELM_VARS = ("TSA", "RAIN", "SNOW", "QRUNOFF", "QOVER", "QDRAI")


def _build_elm_multi_domain_selector(
    ds: s2d_base._UnifiedNC,
    probe_var: str,
    huc06_parts: list[tuple[np.ndarray, list[np.ndarray], tuple[float, float, float, float]]],
) -> dict[str, Any]:
    """Build simultaneous `box`, `huc06`, `east`, `cw` weights on the minimal TVA slab."""
    lat = ds.read_var("lat")
    lon360 = s2d_base._lon_360(ds.read_var("lon"))
    vshape = ds.shape(probe_var)
    is_2d = len(vshape) == 3

    if is_2d:
        lat_idx = np.where((lat >= LAT_S) & (lat <= LAT_N))[0]
        lon_idx = np.where(s2d_base._in_tva_lon(lon360))[0]
        sub_lat = lat[lat_idx]
        sub_lon360 = lon360[lon_idx]
        lf = None
        if ds.has("landfrac"):
            lf_raw = ds.read_var("landfrac")[np.ix_(lat_idx, lon_idx)]
            lf = np.where(np.isfinite(lf_raw) & (np.abs(lf_raw) < 1e20), np.clip(lf_raw, 0.0, 1.0), 0.0)
        dom_w, _ = build_regular_grid_domain_weights(sub_lat, sub_lon360, lf, huc06_parts, sub_k=10)
        return {
            "is_2d": True,
            "lat_idx": lat_idx,
            "lon_idx": lon_idx,
            "lo_lat": int(lat_idx[0]),
            "hi_lat": int(lat_idx[-1]) + 1,
            "rel_lat": lat_idx - int(lat_idx[0]),
            "nlat": len(lat),
            "nlon": len(lon360),
            "dom_w": dom_w,
        }

    # Unstructured 1D (ncol): sub-cell 8x8 stencil around each column center using exact steradian area
    idx = np.where((lat >= LAT_S) & (lat <= LAT_N) & s2d_base._in_tva_lon(lon360))[0]
    la_s = lat[idx]
    lo180_s = ((lon360[idx] + 180.0) % 360.0) - 180.0
    if ds.has("area"):
        area_sr = ds.read_var("area")[idx]
        area_sr = np.where(np.isfinite(area_sr) & (np.abs(area_sr) < 1e20) & (area_sr > 0.0), area_sr, 0.0)
        # Approximate angular half-width of cell in degrees from steradian area
        h_deg = 0.5 * np.sqrt(np.maximum(area_sr, 1e-6)) * (180.0 / math.pi)
    else:
        area_sr = np.cos(np.deg2rad(la_s))
        h_deg = np.full_like(la_s, 0.5)
    lf_s = np.ones_like(area_sr)
    if ds.has("landfrac"):
        lf_raw = ds.read_var("landfrac")[idx]
        lf_s = np.where(np.isfinite(lf_raw) & (np.abs(lf_raw) < 1e20), np.clip(lf_raw, 0.0, 1.0), 0.0)

    base_w = area_sr * lf_s
    w_box = base_w.copy()
    w_huc = np.zeros_like(base_w)
    w_east = np.zeros_like(base_w)
    w_cw = np.zeros_like(base_w)
    u = np.linspace(-0.875, 0.875, 8)
    for k in range(idx.size):
        if base_w[k] <= 0.0:
            continue
        dy = float(h_deg[k])
        dx = dy / max(math.cos(math.radians(float(la_s[k]))), 0.2)
        xx, yy = np.meshgrid(lo180_s[k] + u * dx, la_s[k] + u * dy, indexing="xy")
        px, py = xx.ravel(), yy.ravel()
        hit = points_in_huc06(px, py, huc06_parts)
        if not np.any(hit):
            continue
        frac_tot = float(np.mean(hit))
        frac_e = float(np.mean(hit & (px >= EAST_WEST_LON_SPLIT)))
        frac_cw = float(np.mean(hit & (px < EAST_WEST_LON_SPLIT)))
        w_huc[k] = base_w[k] * frac_tot
        w_east[k] = base_w[k] * frac_e
        w_cw[k] = base_w[k] * frac_cw

    dom_w = {}
    for name, wv in (("box", w_box), ("huc06", w_huc), ("east", w_east), ("cw", w_cw)):
        s = float(np.sum(wv))
        dom_w[name] = (wv / s) if s > 0.0 else np.zeros_like(wv)
    return {"is_2d": False, "idx": idx, "dom_w": dom_w}


def _read_elm_grid_slab(ds: s2d_base._UnifiedNC, vname: str, sel: dict[str, Any]) -> np.ndarray | None:
    if not ds.has(vname):
        return None
    cr = ds.classic_reader
    if cr is not None and sel["is_2d"] and cr.vars[vname]["nc_type"] in s2d_base._NC_FLOAT_DT:
        vmeta = cr.vars[vname]
        dt_str, isz = s2d_base._NC_FLOAT_DT[vmeta["nc_type"]]
        nlon = int(sel["nlon"])
        lo_lat, hi_lat = int(sel["lo_lat"]), int(sel["hi_lat"])
        row_bytes = nlon * isz
        slab_bytes = (hi_lat - lo_lat) * row_bytes
        raw = os.pread(cr._fp.fileno(), slab_bytes, int(vmeta["begin"]) + lo_lat * row_bytes)
        slab = np.frombuffer(raw, dtype=dt_str).reshape(hi_lat - lo_lat, nlon)
        return slab[np.ix_(sel["rel_lat"], sel["lon_idx"])].astype(np.float64)
    arr = ds.read_var(vname, take_first_time=True)
    return arr[np.ix_(sel["lat_idx"], sel["lon_idx"])].astype(np.float64) if sel["is_2d"] else arr[sel["idx"]].astype(np.float64)


def _read_elm_root_grid(ds: s2d_base._UnifiedNC, sel: dict[str, Any]) -> np.ndarray | None:
    if not ds.has("H2OSOI"):
        return None
    cr = ds.classic_reader
    if cr is not None and sel["is_2d"] and cr.vars["H2OSOI"]["nc_type"] in s2d_base._NC_FLOAT_DT:
        vmeta = cr.vars["H2OSOI"]
        dt_str, isz = s2d_base._NC_FLOAT_DT[vmeta["nc_type"]]
        nlat, nlon = int(sel["nlat"]), int(sel["nlon"])
        lo_lat, hi_lat = int(sel["lo_lat"]), int(sel["hi_lat"])
        nlev = vmeta["shape"][1]
        lev_lo, lev_hi = (2, 6) if nlev >= 6 else (0, nlev)
        lev_bytes = nlat * nlon * isz
        row_bytes = nlon * isz
        slab_bytes = (hi_lat - lo_lat) * row_bytes
        start_off = int(vmeta["begin"]) + lev_lo * lev_bytes + lo_lat * row_bytes
        end_off = int(vmeta["begin"]) + (lev_hi - 1) * lev_bytes + lo_lat * row_bytes + slab_bytes
        buf = os.pread(cr._fp.fileno(), end_off - start_off, start_off)
        slabs = []
        for lev in range(lev_lo, lev_hi):
            rel = (lev - lev_lo) * lev_bytes
            slab = np.frombuffer(buf, dtype=dt_str, count=(hi_lat - lo_lat) * nlon, offset=rel).reshape(hi_lat - lo_lat, nlon)
            slabs.append(slab[np.ix_(sel["rel_lat"], sel["lon_idx"])].astype(np.float64))
        h2o_sub = np.stack(slabs, axis=0)
    else:
        h2o = ds.read_var("H2OSOI", take_first_time=True)
        h2o_lev = h2o[2:6] if (h2o.ndim >= 2 and h2o.shape[0] >= 6) else h2o
        h2o_sub = h2o_lev[:, sel["lat_idx"]][:, :, sel["lon_idx"]] if sel["is_2d"] else h2o_lev[:, sel["idx"]]
    ok = np.isfinite(h2o_sub) & (np.abs(h2o_sub) < 1e20)
    if not np.any(ok):
        return None
    cnt = np.sum(ok, axis=0)
    return np.where(cnt > 0, np.sum(np.where(ok, h2o_sub, 0.0), axis=0) / np.where(cnt > 0, cnt, 1), np.nan)


def _collapse_domains(grid_arr: np.ndarray | None, dom_w: dict[str, np.ndarray]) -> dict[str, float]:
    if grid_arr is None:
        return {d: float("nan") for d in dom_w}
    return {d: s2d_base._weighted_mean(grid_arr, w) for d, w in dom_w.items()}


def _read_elm_h1_monthly_multi(
    h1_files: list[Path],
    needed_yms: set[tuple[int, int]],
    huc06_parts: list[tuple[np.ndarray, list[np.ndarray], tuple[float, float, float, float]]],
    min_days: int = 25,
) -> dict[tuple[int, int], tuple[dict[str, dict[str, float]], dict[str, float]]]:
    """Read daily elm.h1 onto the minimal TVA slab once and collapse onto all 4 domain masks."""
    if not h1_files or not needed_yms:
        return {}

    elm_sel: dict[str, Any] | None = None
    var_sums: dict[tuple[int, int], dict[str, np.ndarray]] = {}
    var_cnts: dict[tuple[int, int], dict[str, np.ndarray]] = {}
    h2o_sums: dict[tuple[int, int], np.ndarray] = {}
    h2o_cnts: dict[tuple[int, int], np.ndarray] = {}
    day_counts: dict[tuple[int, int], int] = defaultdict(int)

    for fp in h1_files:
        try:
            with s2d_base._UnifiedNC(fp) as ds:
                if not ds.has("mcdate"):
                    continue
                mcdate = ds.read_var("mcdate").astype(np.int64)
                tb = ds.read_var("time_bounds") if ds.has("time_bounds") else None
                rec_yms = []
                for rec in range(len(mcdate)):
                    if tb is not None and tb.ndim == 2 and (tb[rec, 1] - tb[rec, 0]) < 0.5:
                        continue
                    ym = s2d_base._noleap_prev_day_ym(int(mcdate[rec]))
                    if ym in needed_yms:
                        rec_yms.append((rec, ym))
                if not rec_yms:
                    continue

                if elm_sel is None:
                    probe = next((v for v in ("QRUNOFF", "TSA", "RAIN", "SNOW") if ds.has(v)), None)
                    if probe is None:
                        continue
                    elm_sel = _build_elm_multi_domain_selector(ds, probe, huc06_parts)

                present_vars = [v for v in HUC_ELM_VARS if ds.has(v)]
                has_h2o = ds.has("H2OSOI")
                cr = ds.classic_reader
                is_2d = elm_sel["is_2d"]
                if is_2d:
                    lat_idx, lon_idx = elm_sel["lat_idx"], elm_sel["lon_idx"]
                    lo_lat, hi_lat = int(elm_sel["lo_lat"]), int(elm_sel["hi_lat"])
                    nlat, nlon = int(elm_sel["nlat"]), int(elm_sel["nlon"])
                    rel_lat = elm_sel["rel_lat"]
                    grid_shape = (len(lat_idx), len(lon_idx))
                else:
                    idx1d = elm_sel["idx"]
                    grid_shape = (len(idx1d),)

                read_items: list[tuple[int, str]] = []
                if cr is not None:
                    for vn in present_vars:
                        read_items.append((int(cr.vars[vn]["begin"]), vn))
                    if has_h2o:
                        read_items.append((int(cr.vars["H2OSOI"]["begin"]), "H2OSOI"))
                    read_items.sort()
                else:
                    read_items = [(i, vn) for i, vn in enumerate(present_vars)]
                    if has_h2o:
                        read_items.append((len(read_items), "H2OSOI"))

                use_fast = cr is not None and is_2d and all(cr.vars[vn]["nc_type"] in s2d_base._NC_FLOAT_DT for _, vn in read_items)
                pieces: list[tuple[str, int, int, str]] = []
                if use_fast:
                    for _, vn in read_items:
                        vmeta = cr.vars[vn]
                        dt_str, isz = s2d_base._NC_FLOAT_DT[vmeta["nc_type"]]
                        row_bytes = nlon * isz
                        slab_bytes = (hi_lat - lo_lat) * row_bytes
                        if vn == "H2OSOI":
                            nlev = vmeta["shape"][1]
                            lev_lo, lev_hi = (2, 6) if nlev >= 6 else (0, nlev)
                            lev_bytes = nlat * nlon * isz
                            for lev in range(lev_lo, lev_hi):
                                s_off = int(vmeta["begin"]) + lev * lev_bytes + lo_lat * row_bytes
                                pieces.append((f"H2OSOI:{lev}", s_off, slab_bytes, dt_str))
                        else:
                            s_off = int(vmeta["begin"]) + lo_lat * row_bytes
                            pieces.append((vn, s_off, slab_bytes, dt_str))
                    pieces.sort(key=lambda x: x[1])
                    fd = cr._fp.fileno()
                    recsize = int(cr.recsize)
                    slab_elems = (hi_lat - lo_lat) * nlon

                for rec, ym in rec_yms:
                    day_counts[ym] += 1
                    var_sums.setdefault(ym, {})
                    var_cnts.setdefault(ym, {})
                    if use_fast:
                        rec_base = rec * recsize
                        h2o_day = []
                        for vn, s_off, slab_bytes, dt_str in pieces:
                            buf = os.pread(fd, slab_bytes, rec_base + s_off)
                            slab = np.frombuffer(buf, dtype=dt_str, count=slab_elems).reshape(hi_lat - lo_lat, nlon)
                            sub = slab[np.ix_(rel_lat, lon_idx)].astype(np.float64)
                            if vn.startswith("H2OSOI:"):
                                h2o_day.append(sub)
                            else:
                                ok = np.isfinite(sub) & (np.abs(sub) < 1e20)
                                if vn not in var_sums[ym]:
                                    var_sums[ym][vn] = np.zeros(grid_shape, dtype=np.float64)
                                    var_cnts[ym][vn] = np.zeros(grid_shape, dtype=np.int64)
                                var_sums[ym][vn] += np.where(ok, sub, 0.0)
                                var_cnts[ym][vn] += ok.astype(np.int64)
                        if h2o_day:
                            hs = np.stack(h2o_day, axis=0)
                            ok_h = np.isfinite(hs) & (np.abs(hs) < 1e20)
                            if np.any(ok_h):
                                cnt_l = np.sum(ok_h, axis=0)
                                valid_g = cnt_l > 0
                                rday = np.where(valid_g, np.sum(np.where(ok_h, hs, 0.0), axis=0) / np.where(valid_g, cnt_l, 1), 0.0)
                                if ym not in h2o_sums:
                                    h2o_sums[ym] = np.zeros(grid_shape, dtype=np.float64)
                                    h2o_cnts[ym] = np.zeros(grid_shape, dtype=np.int64)
                                h2o_sums[ym] += rday
                                h2o_cnts[ym] += valid_g.astype(np.int64)
                        continue

                    for _, vn in read_items:
                        if vn == "H2OSOI":
                            h2o = ds.read_var("H2OSOI", rec_index=rec)
                            h2o_lev = h2o[2:6] if (h2o.ndim >= 2 and h2o.shape[0] >= 6) else h2o
                            hs = h2o_lev[:, lat_idx][:, :, lon_idx] if is_2d else h2o_lev[:, idx1d]
                            ok_h = np.isfinite(hs) & (np.abs(hs) < 1e20)
                            if np.any(ok_h):
                                cnt_l = np.sum(ok_h, axis=0)
                                valid_g = cnt_l > 0
                                rday = np.where(valid_g, np.sum(np.where(ok_h, hs, 0.0), axis=0) / np.where(valid_g, cnt_l, 1), 0.0)
                                if ym not in h2o_sums:
                                    h2o_sums[ym] = np.zeros(grid_shape, dtype=np.float64)
                                    h2o_cnts[ym] = np.zeros(grid_shape, dtype=np.int64)
                                h2o_sums[ym] += rday
                                h2o_cnts[ym] += valid_g.astype(np.int64)
                        else:
                            arr = ds.read_var(vn, rec_index=rec)
                            sub = arr[np.ix_(lat_idx, lon_idx)] if is_2d else arr[idx1d]
                            ok = np.isfinite(sub) & (np.abs(sub) < 1e20)
                            if vn not in var_sums[ym]:
                                var_sums[ym][vn] = np.zeros(grid_shape, dtype=np.float64)
                                var_cnts[ym][vn] = np.zeros(grid_shape, dtype=np.int64)
                            var_sums[ym][vn] += np.where(ok, sub, 0.0)
                            var_cnts[ym][vn] += ok.astype(np.int64)
        except Exception:
            continue

    if elm_sel is None:
        return {}
    dom_w = elm_sel["dom_w"]
    out: dict[tuple[int, int], tuple[dict[str, dict[str, float]], dict[str, float]]] = {}
    for ym, ndays in day_counts.items():
        if ndays < min_days:
            continue
        vmap: dict[str, dict[str, float]] = {}
        for vn in HUC_ELM_VARS:
            if vn in var_sums.get(ym, {}):
                cnt = var_cnts[ym][vn]
                mg = np.where(cnt > 0, var_sums[ym][vn] / np.where(cnt > 0, cnt, 1), np.nan)
                vmap[vn] = _collapse_domains(mg, dom_w)
            else:
                vmap[vn] = {d: float("nan") for d in dom_w}
        if ym in h2o_sums:
            cnt = h2o_cnts[ym]
            mh = np.where(cnt > 0, h2o_sums[ym] / np.where(cnt > 0, cnt, 1), np.nan)
            sw_dom = _collapse_domains(mh, dom_w)
        else:
            sw_dom = {d: float("nan") for d in dom_w}
        out[ym] = (vmap, sw_dom)
    return out


def _build_eam_multi_domain_selector(
    ds: s2d_base._UnifiedNC,
    huc06_parts: list[tuple[np.ndarray, list[np.ndarray], tuple[float, float, float, float]]],
) -> dict[str, Any]:
    """Build EAM SST + multi-domain (`box`, `huc06`, `east`, `cw`) weights on unstructured ncol grid."""
    sel = s2d_base._build_eam_sst_selector(ds)
    lat = ds.read_var("lat")
    lon360 = s2d_base._lon_360(ds.read_var("lon"))
    lon180 = ((lon360 + 180.0) % 360.0) - 180.0
    if ds.has("area"):
        area_sr = ds.read_var("area")
        area_sr = np.where(np.isfinite(area_sr) & (np.abs(area_sr) < 1e20) & (area_sr > 0.0), area_sr, 0.0)
    else:
        area_sr = np.cos(np.deg2rad(lat))

    # Pad candidate bbox by ~1.5 deg so ~1.35-deg ne30pg2 cells overlapping HUC-06 rims are included
    cand = np.where((lat >= 32.5) & (lat <= 39.3) & (lon180 >= -92.0) & (lon180 <= -79.5))[0]
    la_c = lat[cand]
    lo180_c = lon180[cand]
    lo360_c = lon360[cand]
    a_c = area_sr[cand]

    in_box = (la_c >= LAT_S) & (la_c <= LAT_N) & s2d_base._in_tva_lon(lo360_c)
    w_box = np.where(in_box, a_c, 0.0)
    w_huc = np.zeros_like(a_c)
    w_east = np.zeros_like(a_c)
    w_cw = np.zeros_like(a_c)

    u = np.linspace(-0.875, 0.875, 8)
    for k in range(cand.size):
        if a_c[k] <= 0.0:
            continue
        dy = 0.5 * math.sqrt(max(float(a_c[k]), 1e-6)) * (180.0 / math.pi)
        dx = dy / max(math.cos(math.radians(float(la_c[k]))), 0.2)
        xx, yy = np.meshgrid(lo180_c[k] + u * dx, la_c[k] + u * dy, indexing="xy")
        px, py = xx.ravel(), yy.ravel()
        hit = points_in_huc06(px, py, huc06_parts)
        if not np.any(hit):
            continue
        w_huc[k] = a_c[k] * float(np.mean(hit))
        w_east[k] = a_c[k] * float(np.mean(hit & (px >= EAST_WEST_LON_SPLIT)))
        w_cw[k] = a_c[k] * float(np.mean(hit & (px < EAST_WEST_LON_SPLIT)))

    dom_w = {}
    for name, wv in (("box", w_box), ("huc06", w_huc), ("east", w_east), ("cw", w_cw)):
        s = float(np.sum(wv))
        dom_w[name] = (wv / s) if s > 0.0 else np.zeros_like(wv)
    sel["cand_idx"] = cand
    sel["dom_w"] = dom_w
    return sel


def _read_eam_h1_monthly_multi(
    h1_files: list[Path],
    needed_yms: set[tuple[int, int]],
    need_tva_atm_yms: set[tuple[int, int]],
    huc06_parts: list[tuple[np.ndarray, list[np.ndarray], tuple[float, float, float, float]]],
    min_days: int = 25,
) -> tuple[
    dict[tuple[int, int], tuple[float, float]],
    dict[tuple[int, int], dict[str, float]],
    dict[tuple[int, int], dict[str, float]],
]:
    """Aggregate daily eam.h1 TS (nino34, gulf) + optional multi-domain TREFHT/PRECT fallback."""
    if not h1_files or not needed_yms:
        return {}, {}, {}

    eam_sel: dict[str, Any] | None = None
    acc_sst: dict[tuple[int, int], dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    acc_t2m: dict[tuple[int, int], dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    acc_tp: dict[tuple[int, int], dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))

    for fp in h1_files:
        try:
            with s2d_base._UnifiedNC(fp) as fa:
                if not fa.has("date"):
                    continue
                dates = fa.read_var("date").astype(np.int64)
                tb = fa.read_var("time_bnds") if fa.has("time_bnds") else None
                rec_yms: list[tuple[int, tuple[int, int]]] = []
                for rec in range(len(dates)):
                    if tb is not None and tb.ndim == 2 and (tb[rec, 1] - tb[rec, 0]) < 0.5:
                        continue
                    ym = s2d_base._noleap_prev_day_ym(int(dates[rec]))
                    if ym in needed_yms:
                        rec_yms.append((rec, ym))
                if not rec_yms:
                    continue

                if eam_sel is None:
                    eam_sel = _build_eam_multi_domain_selector(fa, huc06_parts)

                ts_var = "TS" if fa.has("TS") else ("TREFHT" if fa.has("TREFHT") else None)
                need_atm_here = any(ym in need_tva_atm_yms for _, ym in rec_yms)
                has_tref = need_atm_here and fa.has("TREFHT")
                has_prect = need_atm_here and fa.has("PRECT")
                has_precc_l = need_atm_here and (not has_prect) and fa.has("PRECC") and fa.has("PRECL")

                want_vars: list[str] = []
                if ts_var:
                    want_vars.append(ts_var)
                if has_tref and "TREFHT" not in want_vars:
                    want_vars.append("TREFHT")
                if has_prect:
                    want_vars.append("PRECT")
                elif has_precc_l:
                    want_vars.extend(["PRECC", "PRECL"])

                cr = fa.classic_reader
                if cr is not None:
                    want_vars.sort(key=lambda vn: int(cr.vars[vn]["begin"]))

                cand_idx = eam_sel["cand_idx"]
                dom_w = eam_sel["dom_w"]

                for rec, ym in rec_yms:
                    rec_need_atm = ym in need_tva_atm_yms
                    rvals: dict[str, np.ndarray] = {}
                    for vn in want_vars:
                        if vn != ts_var and not rec_need_atm:
                            continue
                        rvals[vn] = fa.read_var(vn, rec_index=rec)

                    if ts_var and ts_var in rvals and rvals[ts_var].ndim == 1:
                        ts = rvals[ts_var]
                        n34 = s2d_base._weighted_mean(ts[eam_sel["n34_idx"]], eam_sel["n34_w"]) - 273.15
                        glf = s2d_base._weighted_mean(ts[eam_sel["gulf_idx"]], eam_sel["gulf_w"]) - 273.15
                        if np.isfinite(n34):
                            acc_sst[ym]["n34"].append(n34)
                        if np.isfinite(glf):
                            acc_sst[ym]["glf"].append(glf)

                    if rec_need_atm:
                        if "TREFHT" in rvals and rvals["TREFHT"].ndim == 1:
                            t_sub = rvals["TREFHT"][cand_idx] - 273.15
                            for dom, wv in dom_w.items():
                                vt = s2d_base._weighted_mean(t_sub, wv)
                                if np.isfinite(vt):
                                    acc_t2m[ym][dom].append(vt)
                        if "PRECT" in rvals and rvals["PRECT"].ndim == 1:
                            p_sub = rvals["PRECT"][cand_idx] * 86400000.0
                            for dom, wv in dom_w.items():
                                vp = s2d_base._weighted_mean(p_sub, wv)
                                if np.isfinite(vp):
                                    acc_tp[ym][dom].append(vp)
                        elif "PRECC" in rvals and "PRECL" in rvals and rvals["PRECC"].ndim == 1:
                            p_sub = (rvals["PRECC"][cand_idx] + rvals["PRECL"][cand_idx]) * 86400000.0
                            for dom, wv in dom_w.items():
                                vp = s2d_base._weighted_mean(p_sub, wv)
                                if np.isfinite(vp):
                                    acc_tp[ym][dom].append(vp)
        except Exception:
            continue

    out_sst: dict[tuple[int, int], tuple[float, float]] = {}
    for ym, d in acc_sst.items():
        n34 = float(np.mean(d["n34"])) if len(d.get("n34", [])) >= min_days else float("nan")
        glf = float(np.mean(d["glf"])) if len(d.get("glf", [])) >= min_days else float("nan")
        if np.isfinite(n34) or np.isfinite(glf):
            out_sst[ym] = (n34, glf)

    out_t2m: dict[tuple[int, int], dict[str, float]] = {}
    for ym, d in acc_t2m.items():
        m = {dom: float(np.mean(vals)) for dom, vals in d.items() if len(vals) >= min_days}
        if m:
            out_t2m[ym] = m

    out_tp: dict[tuple[int, int], dict[str, float]] = {}
    for ym, d in acc_tp.items():
        m = {dom: float(np.mean(vals)) for dom, vals in d.items() if len(vals) >= min_days}
        if m:
            out_tp[ym] = m

    return out_sst, out_t2m, out_tp


def _init_s2d_worker(parts: list[tuple[np.ndarray, list[np.ndarray], tuple[float, float, float, float]]]) -> None:
    global _WORKER_HUC06_PARTS
    _WORKER_HUC06_PARTS = parts


def _process_one_s2d_member_huc06(task: tuple[str, str, str]) -> tuple[str, str, list[dict[str, Any]], str]:
    case_dir_str, member_dir_str, mem_id = task
    case_dir = Path(case_dir_str)
    member_dir = Path(member_dir_str)
    m_case = s2d_base.CASE_RE.search(case_dir.name)
    if not m_case:
        return case_dir.name, mem_id, [], "skipped"
    iy, im, iday = int(m_case.group(1)), int(m_case.group(2)), int(m_case.group(3))
    init_iso = f"{iy:04d}-{im:02d}-{iday:02d}"

    streams = s2d_base._discover_member_streams(member_dir, mem_id)
    lnd_h0, lnd_h1 = streams["lnd_h0"], streams["lnd_h1"]
    atm_h0, atm_h1 = streams["atm_h0"], streams["atm_h1"]
    if not (lnd_h0 or lnd_h1):
        return case_dir.name, mem_id, [], "no_lnd"

    expected_yms: list[tuple[int, int, int]] = []
    for lm in range(1, 25):
        tot_m = (im - 1) + (lm - 1)
        expected_yms.append((lm, iy + tot_m // 12, (tot_m % 12) + 1))

    elm_sel: dict[str, Any] | None = None
    eam_sel: dict[str, Any] | None = None
    elm_monthly: dict[tuple[int, int], tuple[dict[str, dict[str, float]], dict[str, float]]] = {}

    for _, vy, vm in expected_yms:
        fp = lnd_h0.get((vy, vm))
        if fp is None:
            continue
        try:
            with s2d_base._UnifiedNC(fp) as ds:
                if elm_sel is None:
                    probe = next((v for v in ("QRUNOFF", "TSA", "RAIN", "SNOW") if ds.has(v)), None)
                    if probe is None:
                        continue
                    elm_sel = _build_elm_multi_domain_selector(ds, probe, _WORKER_HUC06_PARTS)
                dom_w = elm_sel["dom_w"]
                vmap = {vn: _collapse_domains(_read_elm_grid_slab(ds, vn, elm_sel), dom_w) for vn in HUC_ELM_VARS}
                sw_dom = _collapse_domains(_read_elm_root_grid(ds, elm_sel), dom_w)
                elm_monthly[(vy, vm)] = (vmap, sw_dom)
        except Exception:
            continue

    missing_lnd = {(vy, vm) for _, vy, vm in expected_yms if (vy, vm) not in elm_monthly}
    if missing_lnd and lnd_h1:
        elm_monthly.update(_read_elm_h1_monthly_multi(lnd_h1, missing_lnd, _WORKER_HUC06_PARTS))

    # Internal ENSO/Gulf SST + multi-domain TREFHT/PRECT fallback from EAM (h0 first, h1 fallback)
    eam_sst: dict[tuple[int, int], tuple[float, float]] = {}
    eam_t2m: dict[tuple[int, int], dict[str, float]] = {}
    eam_tp: dict[tuple[int, int], dict[str, float]] = {}
    present_yms = set(elm_monthly.keys())

    for _, vy, vm in expected_yms:
        ym = (vy, vm)
        if ym not in present_yms:
            continue
        afp = atm_h0.get(ym)
        if afp is None:
            continue
        try:
            with s2d_base._UnifiedNC(afp) as fa:
                if eam_sel is None:
                    eam_sel = _build_eam_multi_domain_selector(fa, _WORKER_HUC06_PARTS)
                ts_v = "TS" if fa.has("TS") else ("TREFHT" if fa.has("TREFHT") else None)
                if ts_v:
                    ts = fa.read_var(ts_v, take_first_time=True)
                    if ts.ndim == 1:
                        n34 = s2d_base._weighted_mean(ts[eam_sel["n34_idx"]], eam_sel["n34_w"]) - 273.15
                        glf = s2d_base._weighted_mean(ts[eam_sel["gulf_idx"]], eam_sel["gulf_w"]) - 273.15
                        eam_sst[ym] = (n34, glf)
                vmap_l = elm_monthly[ym][0]
                cand_idx = eam_sel["cand_idx"]
                dom_w = eam_sel["dom_w"]
                if not np.isfinite(vmap_l["TSA"].get("box", float("nan"))) and fa.has("TREFHT"):
                    tr = fa.read_var("TREFHT", take_first_time=True)
                    if tr.ndim == 1:
                        t_sub = tr[cand_idx] - 273.15
                        eam_t2m[ym] = {dom: s2d_base._weighted_mean(t_sub, wv) for dom, wv in dom_w.items()}
                if not np.isfinite(vmap_l["RAIN"].get("box", float("nan"))):
                    if fa.has("PRECT"):
                        pr = fa.read_var("PRECT", take_first_time=True)
                        if pr.ndim == 1:
                            p_sub = pr[cand_idx] * 86400000.0
                            eam_tp[ym] = {dom: s2d_base._weighted_mean(p_sub, wv) for dom, wv in dom_w.items()}
                    elif fa.has("PRECC") and fa.has("PRECL"):
                        pr = fa.read_var("PRECC", take_first_time=True) + fa.read_var("PRECL", take_first_time=True)
                        if pr.ndim == 1:
                            p_sub = pr[cand_idx] * 86400000.0
                            eam_tp[ym] = {dom: s2d_base._weighted_mean(p_sub, wv) for dom, wv in dom_w.items()}
        except Exception:
            continue

    missing_sst = {ym for ym in present_yms if ym not in eam_sst}
    need_tva_atm_yms = {
        ym for ym in present_yms
        if (not np.isfinite(elm_monthly[ym][0]["TSA"].get("box", float("nan"))) and ym not in eam_t2m)
        or (not np.isfinite(elm_monthly[ym][0]["RAIN"].get("box", float("nan"))) and ym not in eam_tp)
    }
    missing_h1_yms = missing_sst | need_tva_atm_yms
    if missing_h1_yms and atm_h1:
        h1_sst, h1_t2m, h1_tp = _read_eam_h1_monthly_multi(
            atm_h1, missing_h1_yms, need_tva_atm_yms, _WORKER_HUC06_PARTS
        )
        for ym, pair in h1_sst.items():
            eam_sst.setdefault(ym, pair)
        for ym, d in h1_t2m.items():
            eam_t2m.setdefault(ym, d)
        for ym, d in h1_tp.items():
            eam_tp.setdefault(ym, d)

    rows: list[dict[str, Any]] = []
    for lm, vy, vm in expected_yms:
        ym = (vy, vm)
        if ym not in elm_monthly:
            continue
        vmap, sw_dom = elm_monthly[ym]
        n34, glf = eam_sst.get(ym, (float("nan"), float("nan")))
        fb_t2m = eam_t2m.get(ym, {})
        fb_tp = eam_tp.get(ym, {})
        row: dict[str, Any] = {
            "init_date": init_iso,
            "init_year": iy,
            "init_month": im,
            "member": mem_id,
            "lead_month": lm,
            "valid_ym": f"{vy:04d}-{vm:02d}",
            "nino34_C": _fmt(n34, 4),
            "gulf_C": _fmt(glf, 4),
            "status": "ok",
        }
        for dom in ("huc06", "east", "cw", "box"):
            tsa = vmap["TSA"][dom]
            rain = vmap["RAIN"][dom]
            snow = vmap["SNOW"][dom]
            t2m_val = (tsa - 273.15) if np.isfinite(tsa) else fb_t2m.get(dom, float("nan"))
            tp_elm = (rain + snow) * 86400.0 if (np.isfinite(rain) and np.isfinite(snow)) else (
                rain * 86400.0 if np.isfinite(rain) else float("nan")
            )
            tp_val = tp_elm if np.isfinite(tp_elm) else fb_tp.get(dom, float("nan"))
            row[f"{dom}_t2m_C"] = _fmt(t2m_val, 4)
            row[f"{dom}_tp_mm_day"] = _fmt(tp_val, 4)
            row[f"{dom}_qrunoff_mm_day"] = _fmt(vmap["QRUNOFF"][dom] * 86400.0, 4)
            row[f"{dom}_qover_mm_day"] = _fmt(vmap["QOVER"][dom] * 86400.0, 4)
            row[f"{dom}_qdrai_mm_day"] = _fmt(vmap["QDRAI"][dom] * 86400.0, 4)
            row[f"{dom}_sw_root_m3m3"] = _fmt(sw_dom[dom], 4)
        rows.append(row)

    return case_dir.name, mem_id, rows, f"ok:{len(rows)}"


def extract_s2d_huc06(
    s2d_root: Path,
    out_csv: Path,
    huc06_parts: list[tuple[np.ndarray, list[np.ndarray], tuple[float, float, float, float]]],
    qc_out: dict[str, Any],
    workers: int,
    shard_idx: int = 0,
    num_shards: int = 1,
    patch_missing_eam: bool = False,
) -> None:
    if not s2d_root.is_dir():
        raise FileNotFoundError(f"S2S2D root not found: {s2d_root}")
    case_dirs = sorted([d for d in s2d_root.iterdir() if d.is_dir() and s2d_base.CASE_RE.search(d.name)])
    all_tasks: list[tuple[str, str, str]] = []
    for c in case_dirs:
        mdirs = sorted([d for d in c.iterdir() if d.is_dir() and s2d_base.MEMBER_RE.search(d.name)])
        if mdirs:
            for md in mdirs:
                mm = s2d_base.MEMBER_RE.search(md.name)
                all_tasks.append((str(c), str(md), mm.group(1) if mm else "EN00"))
        else:
            all_tasks.append((str(c), str(c), "EN00"))

    existing_rows: list[dict[str, Any]] = []
    patch_pairs: set[tuple[str, str]] = set()
    if patch_missing_eam and out_csv.is_file() and num_shards == 1:
        with out_csv.open("r", encoding="utf-8") as fh:
            existing_rows = list(csv.DictReader(fh))
        for r in existing_rows:
            if not r.get("huc06_t2m_C") or not r.get("huc06_tp_mm_day"):
                patch_pairs.add((r["init_date"], r["member"]))
        filtered_tasks: list[tuple[str, str, str]] = []
        for t in all_tasks:
            mc = s2d_base.CASE_RE.search(Path(t[0]).name)
            if not mc:
                continue
            init_iso = f"{int(mc.group(1)):04d}-{int(mc.group(2)):02d}-{int(mc.group(3)):02d}"
            if (init_iso, t[2]) in patch_pairs:
                filtered_tasks.append(t)
        tasks = filtered_tasks
        print(
            f"[S2S2D-HUC06] PATCH mode: re-extracting {len(tasks)} member tasks "
            f"(out of {len(patch_pairs)} pairs with missing t2m/tp; workers={workers})",
            flush=True,
        )
    else:
        tasks = [t for i, t in enumerate(all_tasks) if i % num_shards == shard_idx]
        print(f"[S2S2D-HUC06] {len(tasks)}/{len(all_tasks)} member tasks (workers={workers})", flush=True)

    t0 = time.perf_counter()
    new_rows: list[dict[str, Any]] = []

    with ProcessPoolExecutor(max_workers=workers, initializer=_init_s2d_worker, initargs=(huc06_parts,)) as ex:
        futs = [ex.submit(_process_one_s2d_member_huc06, t) for t in tasks]
        for i, fut in enumerate(as_completed(futs), 1):
            cname, mem_id, rows, msg = fut.result()
            if rows:
                new_rows.extend(rows)
            if i % 50 == 0 or i == len(tasks) or patch_missing_eam:
                print(
                    f"  [{i:3d}/{len(tasks)}] {cname[-10:]}/{mem_id}: {msg} "
                    f"(new_rows={len(new_rows)}, {time.perf_counter()-t0:.1f}s)",
                    flush=True,
                )

    if patch_missing_eam and existing_rows:
        reextracted_pairs = {(r["init_date"], r["member"]) for r in new_rows}
        all_rows = [r for r in existing_rows if (r["init_date"], r["member"]) not in reextracted_pairs]
        all_rows.extend(new_rows)
    else:
        all_rows = new_rows

    all_rows.sort(key=lambda r: (r["init_date"], r["member"], int(r["lead_month"])))
    fieldnames = ["init_date", "init_year", "init_month", "member", "lead_month", "valid_ym"]
    for dom in ("huc06", "east", "cw", "box"):
        fieldnames.extend([
            f"{dom}_t2m_C", f"{dom}_tp_mm_day",
            f"{dom}_qrunoff_mm_day", f"{dom}_qover_mm_day", f"{dom}_qdrai_mm_day",
            f"{dom}_sw_root_m3m3",
        ])
    fieldnames.extend(["nino34_C", "gulf_C", "status"])

    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(all_rows)

    unique_cases = {r["init_date"] for r in all_rows}
    miss_t2m = sum(1 for r in all_rows if not r.get("huc06_t2m_C"))
    miss_tp = sum(1 for r in all_rows if not r.get("huc06_tp_mm_day"))
    qc_out["s2s2d_huc06_rows"] = len(all_rows)
    qc_out["s2s2d_huc06_cases"] = len(unique_cases)
    qc_out["s2s2d_huc06_missing_t2m_rows"] = miss_t2m
    qc_out["s2s2d_huc06_missing_tp_rows"] = miss_tp
    wall = round(time.perf_counter() - t0, 2)
    if patch_missing_eam:
        qc_out["s2s2d_huc06_eam_patch_wall_sec"] = wall
    else:
        qc_out["s2s2d_huc06_wall_sec"] = wall
    print(
        f"[S2S2D-HUC06] DONE: {len(all_rows)} rows across {len(unique_cases)} cases "
        f"(missing t2m={miss_t2m}, tp={miss_tp}) -> {out_csv} "
        f"({out_csv.stat().st_size / 1e6:.2f} MB) in {wall:.1f}s",
        flush=True,
    )


def _run_self_test() -> int:
    """Fast local CPU self-test verifying polygon area, sub-cell integration, and D-1 day shift."""
    parts, src = load_huc06_polygons(None)
    lat = np.arange(32.5, 40.0, 1.0)
    lon = np.arange(268.0, 282.0, 1.0)
    dom_w, areas_km2 = build_regular_grid_domain_weights(lat, lon, None, parts, sub_k=16)
    huc_mi2 = areas_km2["huc06"] * KM2_TO_MI2
    box_mi2 = areas_km2["box"] * KM2_TO_MI2
    east_mi2 = areas_km2["east"] * KM2_TO_MI2
    cw_mi2 = areas_km2["cw"] * KM2_TO_MI2
    assert 35000.0 <= huc_mi2 <= 46000.0, f"Unexpected HUC-06 area: {huc_mi2:.1f} mi^2"
    assert abs((east_mi2 + cw_mi2) - huc_mi2) < 1.0, "East + CW area != HUC-06!"
    for k, w in dom_w.items():
        assert abs(float(np.sum(w)) - 1.0) < 1e-9, f"Weights for {k} do not sum to 1"
    # Verify exact calendar D-1 boundary shift (stamp 2020-01-01 -> 2019-12; stamp 2020-03-01 -> 2020-02 leap!)
    assert _date_to_ym(np.datetime64("2020-01-01", "D"), shift_days=-1) == "2019-12"
    assert _date_to_ym(np.datetime64("2020-03-01", "D"), shift_days=-1) == "2020-02"
    assert _date_to_ym(np.datetime64("2020-02-01", "D"), shift_days=-1) == "2020-01"
    print(
        f"[SELF-TEST PASS] source={src} | "
        f"box={box_mi2:,.0f} mi^2 | huc06={huc_mi2:,.0f} mi^2 "
        f"(east={east_mi2:,.0f}, cw={cw_mi2:,.0f}, ratio={box_mi2/huc_mi2:.2f}x)"
    )
    return 0


def main() -> int:
    default_workers = min(64, max(1, int(os.environ.get("SLURM_CPUS_ON_NODE", os.cpu_count() or 8))))
    p = argparse.ArgumentParser(description="Lux exact-calendar ERA5 (C3) + HUC-06 watershed (C4) extractor")
    p.add_argument("--self-test", action="store_true", help="Run fast offline geometry & date-shift unit test")
    p.add_argument("--geojson", type=Path, default=None, help="Optional path to HUC-06 / elf52 GeoJSON")
    p.add_argument("--daily-root", type=Path, default=None, help="Override root containing *_1deg_daily/")
    p.add_argument("--soil-store", type=Path, default=DEFAULT_SOIL_STORE)
    p.add_argument("--stage-2325", type=Path, default=DEFAULT_STAGE_2325)
    p.add_argument("--s2d-root", type=Path, default=DEFAULT_S2D_ROOT)
    p.add_argument("--out-era5-csv", type=Path, default=PAPER_DIR / "data_staged" / "era5_tva_exact_monthly_hydro_1980_2025.csv")
    p.add_argument("--out-s2d-csv", type=Path, default=PAPER_DIR / "data_staged" / "e3sm_s2s2d_huc06_monthly_10mem.csv")
    p.add_argument("--out-qc-json", type=Path, default=PAPER_DIR / "data_staged" / "lux_exact_era5_huc06_qc.json")
    p.add_argument("--ref-exact-era5", type=Path, default=PAPER_DIR / "data_staged" / "tva_monthly_means_1980_2024.csv")
    p.add_argument("--workers", type=int, default=default_workers)
    p.add_argument("--shard-idx", type=int, default=0)
    p.add_argument("--num-shards", type=int, default=1)
    p.add_argument("--skip-era5", action="store_true")
    p.add_argument("--skip-s2d", action="store_true")
    p.add_argument("--patch-missing-eam", action="store_true", help="Re-extract only (init_date, member) pairs with missing t2m/tp and merge into existing out-s2d-csv")
    args = p.parse_args()

    if args.self_test:
        return _run_self_test()

    huc06_parts, poly_src = load_huc06_polygons(args.geojson)
    print(f"[HUC06] Loaded {len(huc06_parts)} polygon part(s) from {poly_src}", flush=True)

    qc: dict[str, Any] = {}
    if (args.skip_era5 or args.skip_s2d) and args.out_qc_json.is_file():
        try:
            qc = json.loads(args.out_qc_json.read_text(encoding="utf-8"))
        except Exception:
            qc = {}
    qc.update({
        "generated_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "polygon_source": poly_src,
        "east_west_lon_split": EAST_WEST_LON_SPLIT,
        "accumulated_day_shift": -1,
    })

    if not args.skip_era5 and args.shard_idx == 0:
        extract_exact_era5_monthly(
            out_csv=args.out_era5_csv,
            qc_out=qc,
            huc06_parts=huc06_parts,
            daily_root_override=args.daily_root,
            soil_store=args.soil_store,
            stage_2325=args.stage_2325,
            exact_ref_csv=args.ref_exact_era5,
        )

    if not args.skip_s2d:
        extract_s2d_huc06(
            s2d_root=args.s2d_root,
            out_csv=args.out_s2d_csv,
            huc06_parts=huc06_parts,
            qc_out=qc,
            workers=args.workers,
            shard_idx=args.shard_idx,
            num_shards=args.num_shards,
            patch_missing_eam=args.patch_missing_eam,
        )

    if args.shard_idx == 0:
        args.out_qc_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_qc_json.write_text(json.dumps(qc, indent=2) + "\n", encoding="utf-8")
        print(f"[QC] Wrote {args.out_qc_json}", flush=True)
        print(json.dumps(qc, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
